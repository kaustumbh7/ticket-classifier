#!/usr/bin/env python3
"""
Ticket Classifier using Google Gemini API

This script reads tickets from tickets.json, classifies them using Google Gemini,
and outputs results to results.json.
"""

import json
import os
import sys
import time
import re
from typing import Dict, List, Any, Optional
import google.generativeai as genai
from google.api_core import exceptions as google_exceptions
from langfuse import Langfuse


def load_tickets(file_path: str) -> Dict[str, Any]:
    """Load tickets from JSON file."""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"Error: {file_path} not found.")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON in {file_path}: {e}")
        sys.exit(1)


def get_gemini_api_key() -> str:
    """Get Gemini API key from environment variable."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("Error: GEMINI_API_KEY environment variable not set.")
        print("Please set it using: export GEMINI_API_KEY='your-api-key'")
        sys.exit(1)
    return api_key


def get_langfuse_client() -> Optional[Langfuse]:
    """Get Langfuse client if credentials are available."""
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
    base_url = os.getenv("LANGFUSE_BASE_URL", "https://us.cloud.langfuse.com")

    if not secret_key or not public_key:
        return None

    try:
        return Langfuse(
            secret_key=secret_key,
            public_key=public_key,
            host=base_url,
        )
    except Exception as e:
        print(f"Warning: Failed to initialize Langfuse client: {e}")
        return None


def create_classification_prompt(
    categories: Dict[str, str],
    subject: str,
    body: str,
    langfuse_client: Optional[Langfuse] = None,
    prompt_name: str = "ticket-classifier",
) -> str:
    """Create a prompt for ticket classification, retrieving from Langfuse if available."""
    categories_text = "\n".join(
        [f"- {key}: {value}" for key, value in categories.items()]
    )

    # Try to retrieve prompt from Langfuse
    if langfuse_client:
        try:
            langfuse_prompt = langfuse_client.get_prompt(prompt_name, label="latest")
            # Get the prompt template string
            prompt_template = langfuse_prompt.prompt

            # Replace placeholders with actual values
            # Langfuse uses {{variable}} syntax for placeholders
            prompt = prompt_template.replace("{{subject}}", subject)
            prompt = prompt.replace("{{body}}", body)

            return prompt
        except Exception as e:
            print(f"Warning: Failed to retrieve prompt from Langfuse: {e}")
            print("Falling back to default prompt template.")
            # Fall through to default prompt

    # Default prompt template (fallback if Langfuse is not available or fails)
    prompt = f"""You are a customer support ticket classifier for ACME T-Shirt Company.\n\n"
        f"Your job is to read a single customer email and choose ONE—and only one—category code\n"
        f"from the list below. Return the CODE only, no extra words.\n\n"
        f"Categories:\n"
        f"{categories_text}\n\n"
        f"Guidelines:\n"
        f"- CANCEL_REFUND: Customer explicitly requests to cancel AND receive *any* refund (full or partial).\n"
        f"- CANCEL_ONLY: Customer wants to cancel/turn off auto-renew and does *NOT* ask for a refund.\n"
        f"- PRORATED_REFUND: Customer wants to keep the membership but switch annual→monthly *or* requests refund for unused portion while staying subscribed.\n"
        f"- PLATFORM_REDIRECT: Customer joined via Apple/Google in-app purchase and needs instructions (mentions iPhone, iPad, Android, App Store, Google Play, etc.).\n"
        f"- ESCALATE: Use for ANY of the following: \n"
        f"    • Unauthorized or fraudulent charge claims (\"I never signed up\", child used card, stolen card, etc.).\n"
        f"    • Duplicate / incorrect charges that are *not* simply a cancel+refund.\n"
        f"    • Threatening, abusive, or otherwise sensitive situations.\n"
        f"    • The intent is unclear or does not map cleanly to other categories.\n\n"
        f"Ticket Subject: {subject}\n\n"
        f"Ticket Body:\n{body}\n\n"
        f"Respond with only one of these codes: CANCEL_REFUND, CANCEL_ONLY, PRORATED_REFUND, PLATFORM_REDIRECT, ESCALATE."""

    return prompt


def extract_retry_delay(error_message: str) -> float:
    """Extract retry delay from error message."""
    # Look for "Please retry in X.XXs" pattern
    match = re.search(r"Please retry in ([\d.]+)s", error_message)
    if match:
        return float(match.group(1))

    # Look for retry_delay { seconds: X } pattern
    match = re.search(r"retry_delay\s*\{\s*seconds:\s*(\d+)", error_message)
    if match:
        return float(match.group(1))

    # Default to 60 seconds if not found
    return 60.0


def classify_ticket(
    model: Any,
    categories: Dict[str, str],
    ticket: Dict[str, str],
    langfuse_client: Optional[Langfuse] = None,
    prompt_name: str = "ticket-classifier",
    max_retries: int = 3,
) -> str:
    """Classify a single ticket using Gemini API with retry logic for rate limits."""
    subject = ticket.get("subject", "")
    body = ticket.get("body", "")

    prompt = create_classification_prompt(
        categories, subject, body, langfuse_client, prompt_name
    )

    for attempt in range(max_retries):
        try:
            response = model.generate_content(prompt)
            classification = response.text.strip().upper()

            # Validate classification is one of the expected categories
            valid_categories = list(categories.keys())
            if classification not in valid_categories:
                # Try to extract category from response if it contains extra text
                for cat in valid_categories:
                    if cat in classification:
                        classification = cat
                        break
                else:
                    # If still not found, default to ESCALATE
                    print(
                        f"Warning: Invalid classification '{response.text}' for ticket {ticket.get('id')}. Defaulting to ESCALATE."
                    )
                    classification = "ESCALATE"

            return classification

        except google_exceptions.GoogleAPIError as e:
            error_str = str(e)
            # Check if it's a 429 rate limit error
            if (
                "429" in error_str
                or "quota" in error_str.lower()
                or "rate" in error_str.lower()
            ):
                if attempt < max_retries - 1:
                    retry_delay = extract_retry_delay(error_str)
                    # Add a small buffer to the retry delay
                    retry_delay = retry_delay + 1.0
                    print(
                        f"\n  Rate limit exceeded. Waiting {retry_delay:.1f}s before retry ({attempt + 1}/{max_retries})...",
                        end=" ",
                        flush=True,
                    )
                    time.sleep(retry_delay)
                    continue
                else:
                    print(
                        f"\n  Error: Rate limit exceeded after {max_retries} attempts for ticket {ticket.get('id')}."
                    )
                    return "ESCALATE"
            else:
                # Other API errors
                print(
                    f"\n  Error calling Gemini API for ticket {ticket.get('id')}: {e}"
                )
                return "ESCALATE"
        except Exception as e:
            print(f"\n  Unexpected error classifying ticket {ticket.get('id')}: {e}")
            return "ESCALATE"

    # Should not reach here, but just in case
    return "ESCALATE"


def process_tickets(tickets_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Process all tickets and return results."""
    api_key = get_gemini_api_key()
    genai.configure(api_key=api_key)

    # Initialize Langfuse client (optional)
    langfuse_client = get_langfuse_client()
    prompt_name = os.getenv("LANGFUSE_PROMPT_NAME", "ticket-classifier")

    if langfuse_client:
        print(f"Using Langfuse prompt: {prompt_name}")
    else:
        print("Langfuse not configured, using default prompt template")

    # Initialize the model
    try:
        model = genai.GenerativeModel("gemini-2.5-flash-lite")
    except Exception as e:
        print(f"Error initializing Gemini model: {e}")
        sys.exit(1)

    categories = tickets_data["metadata"]["categories"]
    tickets = tickets_data["tickets"]
    results = []

    print(f"Processing {len(tickets)} tickets...")

    for i, ticket in enumerate(tickets, 1):
        ticket_id = ticket.get("id", f"UNKNOWN_{i}")
        expected = ticket.get("expected_classification", "")

        print(f"[{i}/{len(tickets)}] Classifying {ticket_id}...", end=" ", flush=True)

        predicted = classify_ticket(
            model, categories, ticket, langfuse_client, prompt_name
        )
        is_correct = predicted == expected

        result = {
            "ticket_id": ticket_id,
            "predicted_classification": predicted,
            "expected_classification": expected,
            "is_correct": is_correct,
        }
        results.append(result)

        status = "✓" if is_correct else "✗"
        print(f"{status} Predicted: {predicted}, Expected: {expected}")

    return results


def save_results(results: List[Dict[str, Any]], output_path: str):
    """Save results to JSON file."""
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        print(f"\nResults saved to {output_path}")
    except Exception as e:
        print(f"Error saving results to {output_path}: {e}")
        sys.exit(1)


def print_summary(results: List[Dict[str, Any]]):
    """Print classification summary statistics."""
    total = len(results)
    correct = sum(1 for r in results if r["is_correct"])
    accuracy = (correct / total * 100) if total > 0 else 0

    print("\n" + "=" * 60)
    print("Classification Summary")
    print("=" * 60)
    print(f"Total tickets: {total}")
    print(f"Correct: {correct}")
    print(f"Incorrect: {total - correct}")
    print(f"Accuracy: {accuracy:.2f}%")
    print("=" * 60)

    # Show incorrect classifications
    incorrect = [r for r in results if not r["is_correct"]]
    if incorrect:
        print("\nIncorrect Classifications:")
        for r in incorrect:
            print(
                f"  {r['ticket_id']}: Predicted '{r['predicted_classification']}', Expected '{r['expected_classification']}'"
            )


def main():
    """Main function."""
    input_file = "tickets.json"
    output_file = "results.json"

    print("Ticket Classifier using Google Gemini API")
    print("=" * 60)

    # Load tickets
    tickets_data = load_tickets(input_file)

    # Process tickets
    results = process_tickets(tickets_data)

    # Save results
    save_results(results, output_file)

    # Print summary
    print_summary(results)


if __name__ == "__main__":
    main()

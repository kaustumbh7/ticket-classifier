# Ticket Classifier

A Python script that classifies customer support tickets using Google Gemini's API.

## Setup

1. Create and activate a virtual environment named `.venv`:

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Set your Google Gemini API key as an environment variable:

```bash
export GEMINI_API_KEY='your-api-key-here'
```

To get a Gemini API key:

- Visit [Google AI Studio](https://makersuite.google.com/app/apikey)
- Create a new API key
- Copy and set it as the environment variable

4. (Optional) Configure Langfuse for prompt management:

```bash
export LANGFUSE_SECRET_KEY='sk-lf-...'
export LANGFUSE_PUBLIC_KEY='pk-lf-...'
export LANGFUSE_BASE_URL='https://cloud.langfuse.com'  # or 'https://us.cloud.langfuse.com' for US region
export LANGFUSE_PROMPT_NAME='ticket-classifier'  # optional, defaults to 'ticket-classifier'
```

To get Langfuse API keys:

- Visit [Langfuse](https://langfuse.com/) and create an account
- Create a new project
- Go to project settings to get your API keys
- Create a prompt named `ticket-classifier` (or your custom name) in the Langfuse UI
- The prompt should use placeholders: `{{categories_text}}`, `{{subject}}`, and `{{body}}`

**Note**: If Langfuse is not configured, the script will fall back to using a default prompt template.

## Usage

Run the classifier:

```bash
python classify_tickets.py
```

The script will:

1. Read tickets from `tickets.json`
2. Classify each ticket using Google Gemini API
3. Compare predictions against expected labels
4. Output results to `results.json`
5. Display a summary with accuracy statistics

## Output Format

The `results.json` file contains an array of objects with the following structure:

```json
[
  {
    "ticket_id": "TICKET_001",
    "predicted_classification": "CANCEL_REFUND",
    "expected_classification": "CANCEL_REFUND",
    "is_correct": true
  },
  ...
]
```

## Categories

- `CANCEL_REFUND`: Customer wants to cancel AND get a refund
- `CANCEL_ONLY`: Customer wants to cancel, no refund requested
- `PRORATED_REFUND`: Customer wants to switch from annual to monthly billing
- `PLATFORM_REDIRECT`: Customer subscribed via iOS/Android app store
- `ESCALATE`: Unclear intent, edge case, or requires human judgment

## Prompt Management and Evaluation

The prompt in this project was developed leveraging **[Langfuse](https://langfuse.com/)** as a prompt library and evaluation platform for managing and testing different prompt versions.

### Langfuse Usage

- **Prompt Library**: Langfuse is used to store and version control different prompt templates, allowing for easy comparison and iteration of prompt designs.
- **Evaluation Framework**: Langfuse enables running evaluations across multiple prompt versions to compare performance metrics, accuracy, and classification quality.
- **Version Tracking**: Different prompt iterations are tracked and compared to identify the most effective prompt configuration for the ticket classification task.

The prompt used in this script has been refined through iterative testing and evaluation using Langfuse's evaluation tools, comparing different prompt structures and guidelines to optimize classification accuracy.

## Error Handling

The script implements comprehensive error handling to ensure robust operation:

### File I/O Errors

- **Missing Input File**: If `tickets.json` is not found, the script displays an error message and exits gracefully.
- **Invalid JSON**: If `tickets.json` contains malformed JSON, the script catches `JSONDecodeError`, displays the parsing error, and exits.
- **Write Errors**: If `results.json` cannot be written (permissions, disk space, etc.), the script displays an error and exits.

### API Configuration Errors

- **Missing API Key**: If the `GEMINI_API_KEY` environment variable is not set, the script displays clear instructions on how to set it and exits.
- **Model Initialization Errors**: If the Gemini model cannot be initialized (invalid model name, API connection issues, etc.), the script displays the error and exits.

### API Rate Limiting (429 Errors)

The script automatically handles rate limit errors with intelligent retry logic:

- **Automatic Detection**: Detects 429 errors, quota exceeded, or rate limit messages in API responses.
- **Retry Delay Extraction**: Parses the retry delay from the error message using two patterns:
  - `"Please retry in X.XXs"` format
  - `retry_delay { seconds: X }` format
  - Defaults to 60 seconds if no delay is found
- **Automatic Retry**: Waits for the specified delay (plus a 1-second buffer) and retries the request.
- **Configurable Retries**: Attempts up to 3 retries per ticket (configurable via `max_retries` parameter).
- **Graceful Fallback**: After exhausting all retries, defaults to `ESCALATE` classification and continues processing other tickets.
- **Progress Feedback**: Displays retry progress messages to keep users informed.

### Other API Errors

- **Non-Rate-Limit API Errors**: Any other Google API errors (authentication, invalid requests, etc.) are caught and the ticket is classified as `ESCALATE` to allow processing to continue.

### Invalid API Responses

- **Invalid Classification Codes**: If the API returns a classification code that doesn't match any valid category:
  - Attempts to extract a valid category code from the response (handles cases where extra text is included)
  - If no valid category is found, displays a warning and defaults to `ESCALATE`
  - Processing continues for remaining tickets

### Unexpected Errors

- **General Exceptions**: Any unexpected errors during ticket classification are caught, logged, and the ticket is classified as `ESCALATE` to prevent the entire process from failing.

### Error Recovery Strategy

The script is designed to be resilient:

- **Fail-Safe Default**: All error cases default to `ESCALATE` classification rather than crashing, ensuring all tickets are processed.
- **Partial Success**: If some tickets fail, the script continues processing remaining tickets and saves all successful classifications.
- **Clear Error Messages**: All errors include descriptive messages to help diagnose issues.
- **Graceful Degradation**: Rate limit errors trigger automatic retries, while other errors allow the script to continue with a safe default classification.

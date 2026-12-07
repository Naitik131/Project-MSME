import { ApiError } from '../api/client'

/** User-facing explanation for errors from POST /conversations/{id}/process. */
export function processingErrorMessage(error: Error): string {
  if (error instanceof ApiError) {
    switch (error.status) {
      case 409:
        return 'This conversation is already being processed. Wait a moment and try again.'
      case 422:
        return `The request was rejected: ${error.message}`
      case 503:
        return 'AI processing is not configured on the server (missing Gemini API key). Stored data is unaffected.'
      case 404:
        return 'This conversation no longer exists.'
      case 0:
        return error.message
    }
  }
  return `Processing failed: ${error.message}`
}

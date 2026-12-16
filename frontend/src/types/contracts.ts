// Generated from contracts/openapi.yaml. DO NOT EDIT.
// ConditionalValidation is a compile-time reminder: validate branded DTOs
// against the source JSON Schema at every trust boundary.
export type ConditionalValidation = { readonly __jsonSchemaConditionalValidation: unique symbol };

export type JobName = string;

export type JobRequest = {
  "name": JobName;
  "parameters"?: Record<string, unknown>;
};

export type Receipt = {
  "jobId": string;
  "name": JobName;
  "state": "accepted";
};

export type Cursor = string;

export type JobPage = {
  "items": Array<Receipt>;
  "nextCursor": Cursor | null;
  "hasMore": boolean;
};

export type ErrorInfo = {
  "code": string;
  "message": string;
  "retryable": boolean;
  "details": Record<string, unknown>;
  "traceId": string;
};

export type ErrorBody = {
  "error": ErrorInfo;
};

import { apiFetch } from './client';

export interface AdminCommandRequest {
  message: string;
  locale?: string;
  conversation_id?: string;
}

export interface ProposedActionDTO {
  action_id: string;
  confirmation_token: string;
  action_type: string;
  summary: string;
  details: Record<string, unknown>;
  affected_records: Array<Record<string, unknown>>;
  expires_at: string;
  requires_confirmation: boolean;
}

export interface ActionConfirmRequest {
  action_id: string;
  confirmation_token: string;
  locale?: string;
}

export interface ActionCancelRequest {
  action_id: string;
  confirmation_token?: string;
  locale?: string;
}

export interface ActionExecutionResponse {
  success: boolean;
  message: string;
  action_id: string;
  action_type: string;
  actions_taken: Array<Record<string, unknown>>;
}

export interface AdminCommandResponse {
  message: string;
  conversation_id: string;
  actions_taken?: unknown[];
  proposed_action?: ProposedActionDTO;
}

export async function runAdminCommand(request: AdminCommandRequest): Promise<AdminCommandResponse> {
  return apiFetch<AdminCommandResponse>('/ai/admin/chat', {
    method: 'POST',
    body: JSON.stringify(request),
  });
}

export async function confirmAdminAction(
  request: ActionConfirmRequest
): Promise<ActionExecutionResponse> {
  return apiFetch<ActionExecutionResponse>('/ai/admin/actions/confirm', {
    method: 'POST',
    body: JSON.stringify(request),
  });
}

export async function cancelAdminAction(
  request: ActionCancelRequest
): Promise<ActionExecutionResponse> {
  return apiFetch<ActionExecutionResponse>('/ai/admin/actions/cancel', {
    method: 'POST',
    body: JSON.stringify(request),
  });
}

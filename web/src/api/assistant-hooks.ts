import { useMutation } from '@tanstack/react-query';
import { api } from './client';
import type { AssistantRequest } from './types';

export function useAssistantChat() {
  return useMutation({
    mutationFn: ({
      request,
      signal,
    }: {
      request: AssistantRequest;
      signal: AbortSignal;
    }) => api.assistantChat(request, signal),
    retry: false,
  });
}

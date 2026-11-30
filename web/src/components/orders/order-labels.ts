import { format, parseISO } from 'date-fns';
import type { OrderAction, OrderState } from '@/api/types';

export const orderStateLabels: Record<OrderState, string> = {
  draft: 'Draft',
  pending_approval: 'Pending approval',
  approved: 'Approved',
  rejected: 'Rejected',
  canceled: 'Canceled',
};

export const orderStateVariants = {
  draft: 'secondary',
  pending_approval: 'warning',
  approved: 'success',
  rejected: 'destructive',
  canceled: 'outline',
} as const;

export const orderActionLabels: Record<OrderAction, string> = {
  submit: 'Submit',
  approve: 'Approve',
  reject: 'Reject',
  cancel: 'Cancel order',
};

export const orderTimestamp = (value: string) =>
  format(parseISO(value), 'dd MMM yyyy, HH:mm');

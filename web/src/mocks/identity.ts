import { HttpResponse } from 'msw';
import { demoRoleHeader, isRole } from '@/api/identity';
import type { Me, Role } from '@/api/types';
import { currentMockAccount, mockAccountsCapability } from './account-fixtures';

const permissions: Record<Role, string[]> = {
  analyst: ['read', 'plan:write'],
  buyer: ['read', 'plan:write', 'ops:write', 'order:draft'],
  approver: ['read', 'order:approve', 'audit:read'],
  admin: [
    'read',
    'plan:write',
    'ops:write',
    'order:draft',
    'order:approve',
    'audit:read',
    'data:publish',
  ],
};

export const mockApprovalThreshold = 1_000_000;

export function mockMe(request: Request): Me {
  const accounts = mockAccountsCapability().available;
  const account = accounts ? currentMockAccount(request)?.user : undefined;
  const role = request.headers.get(demoRoleHeader);
  const selected = isRole(role) ? role : 'buyer';
  return {
    tenant: account?.tenant ?? 'demo',
    user: account?.id ?? 'demo-' + selected,
    role: account?.role ?? selected,
    permissions: permissions[account?.role ?? selected],
    auth_mode: accounts ? 'accounts' : 'off',
    signed_in: Boolean(account),
    sign_in_methods: account ? ['password'] : [],
    email: account?.email ?? null,
    demo_identity: !account,
    approval_threshold_inr: mockApprovalThreshold,
  };
}

export function mockProblem(status: number, title: string, detail: string) {
  return HttpResponse.json(
    { type: 'about:blank', title, detail, status },
    {
      status,
      headers: { 'Content-Type': 'application/problem+json' },
    },
  );
}

export function mockDenied(me: Me, permission: string, action: string) {
  if (!me.permissions.includes(permission)) {
    return mockProblem(
      403,
      'Forbidden',
      'The ' + me.role + ' role cannot ' + action + '.',
    );
  }
}

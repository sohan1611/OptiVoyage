import { HttpResponse } from 'msw';
import { demoRoleHeader, isRole } from '@/api/identity';
import type { Me, Role } from '@/api/types';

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
  const role = request.headers.get(demoRoleHeader);
  const selected = isRole(role) ? role : 'buyer';
  return {
    tenant: 'demo',
    user: 'demo-' + selected,
    role: selected,
    permissions: permissions[selected],
    auth_mode: 'off',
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

import { useState } from 'react';
import { useAccountUsers, useUpdateUserRole } from '@/api/account-hooks';
import { isRole, roles, roleLabel } from '@/api/identity';
import { useCanManageUsers, useMe } from '@/api/identity-hooks';
import type { Role, UserAccount } from '@/api/types';
import { PageHeader } from '@/components/layout/page-header';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { QueryState } from '@/components/ui/query-state';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';

function UserRow({ user, self }: { user: UserAccount; self: boolean }) {
  const [draft, setDraft] = useState<Role>();
  const update = useUpdateUserRole(user.id, self);
  const role = draft ?? user.role;
  return (
    <TableRow>
      <TableHead
        scope="row"
        className="font-medium wrap-anywhere text-foreground"
      >
        {user.email}
      </TableHead>
      <TableCell>{roleLabel[user.role]}</TableCell>
      <TableCell className="min-w-48">
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (role !== user.role && !update.isPending)
              update.mutate(role, { onSuccess: () => setDraft(undefined) });
          }}
        >
          <select
            aria-label={'Role for ' + user.email}
            className="h-9 rounded-md border border-input bg-linen px-2"
            value={role}
            disabled={update.isPending}
            onChange={(event) => {
              if (isRole(event.target.value)) {
                update.reset();
                setDraft(event.target.value);
              }
            }}
          >
            {roles.map((item) => (
              <option value={item} key={item}>
                {roleLabel[item]}
              </option>
            ))}
          </select>
          <Button
            type="submit"
            variant="outline"
            size="sm"
            aria-label={'Save role for ' + user.email}
            disabled={role === user.role || update.isPending}
          >
            {update.isPending ? 'Saving…' : 'Save role'}
          </Button>
          {update.error && (
            <p
              role="alert"
              className="w-full text-sm wrap-anywhere text-destructive"
            >
              {update.error.message}
            </p>
          )}
          {update.isSuccess && (
            <p role="status" className="w-full text-sm text-subtle">
              Role saved.
            </p>
          )}
        </form>
      </TableCell>
    </TableRow>
  );
}

export default function Users() {
  const me = useMe();
  const allowed = useCanManageUsers();
  const users = useAccountUsers(allowed);
  const scoped = users.data?.filter((user) => user.tenant === me.data?.tenant);
  return (
    <div className="min-w-0 space-y-5">
      <PageHeader
        eyebrow="Admin / Workspace access"
        title="Users & access"
        description="Review workspace members and update their roles."
      />
      {me.error || (me.isPending && me.fetchStatus !== 'idle') ? (
        <QueryState
          label="account access"
          error={me.error}
          retry={() => void me.refetch()}
        />
      ) : !allowed ? (
        <EmptyState
          title="Administrator access required"
          description="Sign in as an administrator of this workspace to manage users."
        />
      ) : users.error || !scoped ? (
        <QueryState
          label="workspace users"
          error={users.error}
          retry={() => void users.refetch()}
        />
      ) : scoped.length === 0 ? (
        <EmptyState
          title="No workspace users"
          description="This workspace has no accounts to display."
        />
      ) : (
        <section className="min-w-0 space-y-3 border-t pt-4">
          <h2 className="text-lg font-semibold wrap-anywhere">
            Workspace {me.data?.tenant}
          </h2>
          <Table aria-label="Workspace users">
            <TableHeader>
              <TableRow>
                <TableHead scope="col">Email</TableHead>
                <TableHead scope="col">Current role</TableHead>
                <TableHead scope="col">Change role</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {scoped.map((user) => (
                <UserRow
                  key={user.id}
                  user={user}
                  self={user.id === me.data?.user}
                />
              ))}
            </TableBody>
          </Table>
        </section>
      )}
    </div>
  );
}

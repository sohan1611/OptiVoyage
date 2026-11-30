export function PermissionNotice({ reason }: { reason?: string }) {
  return reason ? (
    <p role="note" className="text-sm text-subtle">
      {reason}
    </p>
  ) : null;
}

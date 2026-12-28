"use client";

import { useCallback, useState } from "react";
import { ActionDialog, type Action } from "./controls";

export function useActions() {
  const [action, open] = useState<Action | null>(null);
  const [version, setVersion] = useState(0);
  const close = useCallback(() => open(null), []);
  const dialog = action && (
    <ActionDialog
      action={action}
      close={close}
      onSuccess={() => setVersion((v) => v + 1)}
    />
  );
  return { open, version, dialog };
}

import { useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Loader2, X } from "lucide-react";
import { getErrorMessage } from "../api/client";
import type { LinkedAccountSummary } from "../api/types";
import { formatNumber } from "../utils/format";

interface UnlinkAccountDialogProps {
  account: LinkedAccountSummary;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onUnlink: () => Promise<void>;
}

export function UnlinkAccountDialog({
  account,
  open,
  onOpenChange,
  onUnlink,
}: UnlinkAccountDialogProps) {
  const [unlinking, setUnlinking] = useState(false);
  const [unlinkError, setUnlinkError] = useState<string | null>(null);

  async function handleConfirmUnlink() {
    setUnlinkError(null);
    setUnlinking(true);
    try {
      await onUnlink();
      onOpenChange(false);
    } catch (err) {
      setUnlinkError(getErrorMessage(err, "Unable to unlink account."));
    } finally {
      setUnlinking(false);
    }
  }

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(nextOpen) => {
        if (unlinking) return;
        onOpenChange(nextOpen);
        if (!nextOpen) {
          setUnlinkError(null);
        }
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-[#0A0908]/75" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-[400px] -translate-x-1/2 -translate-y-1/2 bg-[#1A1916] border border-[#322E28] rounded-[6px] p-5 text-[#EFECE6] shadow-2xl">
          <div className="flex items-start justify-between gap-3">
            <Dialog.Title className="study-display text-[17px] leading-snug text-[#EFECE6]">
              Unlink {account.display_username}?
            </Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                disabled={unlinking}
                aria-label="Close dialog"
                className="p-1 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#22201C] transition-colors disabled:opacity-50"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>

          <Dialog.Description className="mt-2 text-[13px] leading-relaxed text-[#8E887E]">
            This removes the linked account, sync checkpoints, and all{" "}
            <span className="tabular font-semibold text-[#EFECE6]">
              {formatNumber(account.games_count)}
            </span>{" "}
            locally imported{" "}
            {account.games_count === 1 ? "game" : "games"} from this workspace.
            Your original games on{" "}
            {account.platform === "lichess" ? "Lichess" : "Chess.com"} are
            untouched.
          </Dialog.Description>

          {unlinkError && (
            <div
              role="alert"
              className="mt-3.5 rounded-[5px] border border-[#2F2724] bg-[#181614] px-3 py-2 text-xs leading-relaxed text-[#CA6C6C]"
            >
              {unlinkError}
            </div>
          )}

          <div className="mt-5 flex items-center justify-end gap-2">
            <Dialog.Close asChild>
              <button
                type="button"
                disabled={unlinking}
                className="h-8 px-3 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-xs font-semibold text-[#EFECE6] transition-colors disabled:opacity-50"
              >
                Cancel
              </button>
            </Dialog.Close>
            <button
              type="button"
              onClick={() => {
                void handleConfirmUnlink();
              }}
              disabled={unlinking}
              className="h-8 px-3 rounded-[4px] bg-[#8E3535] hover:bg-[#A33E3E] text-xs font-semibold text-[#FAF7F2] inline-flex items-center gap-1.5 transition-colors disabled:opacity-60"
            >
              {unlinking ? (
                <>
                  <Loader2
                    className="w-3.5 h-3.5 motion-safe:animate-spin"
                    aria-hidden="true"
                  />
                  <span>Removing…</span>
                </>
              ) : (
                <span>Remove local archive</span>
              )}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

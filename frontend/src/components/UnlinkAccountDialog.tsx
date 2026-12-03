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
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-[400px] -translate-x-1/2 -translate-y-1/2 bg-[#1B1A17] border border-[#34302A] rounded-[4px] p-5 text-[#EAE6DF]">
          <div className="flex items-start justify-between gap-3">
            <Dialog.Title className="study-display text-[17px] leading-snug text-[#EAE6DF]">
              Unlink {account.display_username}?
            </Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                disabled={unlinking}
                aria-label="Close dialog"
                className="p-1 rounded-[3px] text-[#918B81] hover:text-[#EAE6DF] hover:bg-[#25231F] transition-colors disabled:opacity-50"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>

          <Dialog.Description className="mt-2 text-[13px] leading-relaxed text-[#918B81]">
            This removes the linked account, sync checkpoints, and all{" "}
            <span className="tabular font-semibold text-[#EAE6DF]">
              {formatNumber(account.games_count)}
            </span>{" "}
            locally imported{" "}
            {account.games_count === 1 ? "game" : "games"} from this workspace.
            Your original games on Chess.com are untouched.
          </Dialog.Description>

          {unlinkError && (
            <div
              role="alert"
              className="mt-3.5 rounded-[3px] border border-[#5A2B2B] bg-[#281919] px-3 py-2 text-xs leading-relaxed text-[#E39A9A]"
            >
              {unlinkError}
            </div>
          )}

          <div className="mt-5 flex items-center justify-end gap-2">
            <Dialog.Close asChild>
              <button
                type="button"
                disabled={unlinking}
                className="h-8 px-3 rounded-[3px] bg-[#25231F] hover:bg-[#2E2B26] border border-[#35312B] text-xs font-semibold text-[#EAE6DF] transition-colors disabled:opacity-50"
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
              className="h-8 px-3 rounded-[3px] bg-[#8E3535] hover:bg-[#A33E3E] text-xs font-semibold text-[#FAF7F2] inline-flex items-center gap-1.5 transition-colors disabled:opacity-60"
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

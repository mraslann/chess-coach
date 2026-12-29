import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";

interface PrivacyNoticeModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function PrivacyNoticeModal({
  open,
  onOpenChange,
}: PrivacyNoticeModalProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-[2px]" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(520px,calc(100vw-2rem))] max-h-[85dvh] overflow-y-auto -translate-x-1/2 -translate-y-1/2 rounded-[6px] border border-[#322E28] bg-[#181714] p-6 text-[#EFECE6] shadow-2xl">
          <div className="flex items-start justify-between gap-4 pb-3 border-b border-[#272420]">
            <div>
              <Dialog.Title className="text-base font-bold tracking-[-0.02em]">
                Privacy &amp; Data Notice
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs text-[#8E887E]">
                How Chess Study Room handles your account, games, and optional API keys.
              </Dialog.Description>
            </div>
            <Dialog.Close
              aria-label="Close privacy notice"
              className="p-1 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#24221E] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </Dialog.Close>
          </div>

          <div className="mt-4 space-y-3.5 text-xs leading-relaxed text-[#C9C3B8]">
            <section>
              <h3 className="font-bold text-[#EFECE6] mb-1">1. What we store</h3>
              <p>
                Your login email, a salted scrypt hash of your password, your
                public Chess.com games and Stockfish evaluations, spaced-repetition
                drills, and coaching threads. Your data is strictly isolated to
                your account.
              </p>
            </section>

            <section>
              <h3 className="font-bold text-[#EFECE6] mb-1">
                2. AI Coach &amp; Personal API Keys (BYOK)
              </h3>
              <p>
                When you ask the AI Coach a question or generate a review, the
                relevant chess position, move stats, and your question are sent
                to Google Gemini (on the shared beta quota) or to the provider
                you configure in Account Settings. Personal API keys are encrypted
                at rest and never displayed again after saving.
              </p>
            </section>

            <section>
              <h3 className="font-bold text-[#EFECE6] mb-1">
                3. Cookies &amp; Deletion
              </h3>
              <p>
                Chess Study Room uses a single HttpOnly session cookie solely for
                authentication — no ad trackers or third-party analytics. You can
                permanently delete your account and all stored games, drills,
                coaching threads, and saved keys at any time from{" "}
                <strong className="text-[#EFECE6]">Account Settings</strong>.
              </p>
            </section>

            <p className="pt-2 border-t border-[#272420] text-[11px] text-[#78726A]">
              Chess Study Room is an independent tool and is not affiliated with
              Chess.com.
            </p>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

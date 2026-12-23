import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";

export interface ShortcutsModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

interface ShortcutRow {
  keys: string[];
  description: string;
}

const SHORTCUT_GROUPS: Array<{ title: string; rows: ShortcutRow[] }> = [
  {
    title: "Board navigation",
    rows: [
      { keys: ["←", "→"], description: "Step backward or forward one move" },
      { keys: ["Home", "End"], description: "Jump to starting or final position" },
      { keys: ["[", "]"], description: "Jump to previous or next critical moment" },
      { keys: ["F"], description: "Flip board orientation" },
    ],
  },
  {
    title: "Game list",
    rows: [
      { keys: ["↑", "↓"], description: "Select previous or next game in archive" },
      { keys: ["L"], description: "Toggle the Games sidebar list" },
    ],
  },
  {
    title: "General",
    rows: [
      { keys: ["?"], description: "Open this keyboard shortcut sheet" },
      { keys: ["Esc"], description: "Close open dialogs or drawers" },
    ],
  },
];

export function ShortcutsModal({ open, onOpenChange }: ShortcutsModalProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-[1px]" />
        <Dialog.Content
          aria-label="Keyboard shortcuts"
          className="fixed left-1/2 top-1/2 z-50 w-[min(460px,calc(100vw-24px))] max-h-[85dvh] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[6px] border border-[#2D2924] bg-[#161513] p-5 sm:p-6 text-[#EFECE6] shadow-[0_24px_64px_rgba(0,0,0,0.72)] focus:outline-none"
        >
          <div className="flex items-start justify-between gap-4 pb-3.5 border-b border-[#23201C]">
            <div>
              <Dialog.Title className="text-[16px] font-semibold tracking-[-0.015em] text-[#EFECE6]">
                Keyboard shortcuts
              </Dialog.Title>
              <Dialog.Description className="mt-0.5 text-[12px] text-[#8E887E]">
                Active whenever focus is outside text fields and dialogs.
              </Dialog.Description>
            </div>
            <Dialog.Close
              aria-label="Close keyboard shortcuts"
              className="p-1 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#22201C] transition-colors cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </Dialog.Close>
          </div>

          <div className="divide-y divide-[#23201C]">
            {SHORTCUT_GROUPS.map((group) => (
              <section key={group.title} className="py-4 first:pt-4 last:pb-0">
                <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#8E887E] mb-2.5">
                  {group.title}
                </h2>
                <ul className="space-y-2">
                  {group.rows.map((row) => (
                    <li
                      key={row.description}
                      className="flex items-center justify-between gap-4 text-[13px]"
                    >
                      <span className="text-[#D6D1C7]">{row.description}</span>
                      <span className="inline-flex items-center gap-1 shrink-0">
                        {row.keys.map((keyLabel) => (
                          <kbd
                            key={keyLabel}
                            className="min-w-[24px] px-1.5 py-0.5 text-center rounded-[3px] border border-[#34302A] bg-[#1D1B18] font-mono text-[11px] font-semibold text-[#EFECE6]"
                          >
                            {keyLabel}
                          </kbd>
                        ))}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

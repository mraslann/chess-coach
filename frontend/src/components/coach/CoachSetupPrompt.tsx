interface CoachSetupPromptProps {
  title: string;
  setupHint?: string | null;
  compact?: boolean;
}

export function CoachSetupPrompt({
  title,
  setupHint,
  compact = false,
}: CoachSetupPromptProps) {
  return (
    <div
      data-coach-setup-prompt="true"
      className={`border border-[#272420] bg-[#161513] rounded-[6px] ${
        compact ? "p-4 space-y-2" : "p-5 space-y-2.5"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[14px] font-semibold text-[#EFECE6]">{title}</h3>
        <span className="text-[11.5px] text-[#8E887E]">Optional</span>
      </div>
      <p className="text-[13px] text-[#9A948A] leading-relaxed">
        {setupHint ||
          "AI coaching is off right now. Core Stockfish analysis, Overview trends, and interactive board exploration work completely without any AI key."}
      </p>
      <p className="text-[12px] text-[#78726A] leading-relaxed">
        To turn on AI coaching, configure a Google Gemini key or an
        OpenAI-compatible provider (Groq, OpenRouter, Hugging Face, OpenAI, or
        local Ollama) in your environment and restart the backend.
      </p>
    </div>
  );
}

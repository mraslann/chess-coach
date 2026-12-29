interface SightlineKnightIconProps {
  size?: number;
  className?: string;
}

export function SightlineKnightIcon({
  size = 22,
  className = "",
}: SightlineKnightIconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className={`shrink-0 ${className}`.trim()}
    >
      <rect
        x="1.5"
        y="1.5"
        width="21"
        height="21"
        rx="3"
        stroke="#C89B54"
        strokeWidth={size >= 32 ? 1.4 : 1.5}
        fill="#1B1916"
      />
      <path
        d="M7.5 18.5H16.5V16.5H14.5L15.6 10.6C16 8.3 14.3 6.2 12 5.8L10.3 4.5L9.5 6.4L7.2 8.7L8.4 10.4L10.8 9.6L9.4 12.6L8.2 16.5H7.5V18.5Z"
        fill="#EFECE6"
      />
      <circle cx="11.4" cy="7.9" r="0.85" fill="#C89B54" />
    </svg>
  );
}

interface BrandMarkProps {
  compactOnMobile?: boolean;
}

export function BrandMark({ compactOnMobile = false }: BrandMarkProps) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <SightlineKnightIcon size={22} />
      <span
        className={`text-[15.5px] font-bold tracking-[-0.025em] text-[#EFECE6] whitespace-nowrap ${
          compactOnMobile ? "hidden min-[560px]:inline" : ""
        }`.trim()}
      >
        Chess <span className="font-normal text-[#B6B0A6]">Study Room</span>
      </span>
    </span>
  );
}

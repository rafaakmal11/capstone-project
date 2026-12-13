interface IconProps {
  className?: string;
}

export function LiveCameraIcon({ className = "w-[18px] h-[18px]" }: IconProps) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="square"
      strokeLinejoin="miter"
      aria-hidden="true"
      className={className}
    >
      <rect x="2.5" y="4.5" width="11" height="11" />
      <path d="M13.5 8.5L17.5 6V14L13.5 11.5" />
    </svg>
  );
}

export function AnalyticsBarsIcon({ className = "w-[18px] h-[18px]" }: IconProps) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="square"
      aria-hidden="true"
      className={className}
    >
      <path d="M3 16.5H17" />
      <path d="M5.5 16.5V10.5" />
      <path d="M10 16.5V5.5" />
      <path d="M14.5 16.5V8.5" />
    </svg>
  );
}

export function SlidersIcon({ className = "w-[18px] h-[18px]" }: IconProps) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="square"
      aria-hidden="true"
      className={className}
    >
      <path d="M3 5.5H17" />
      <path d="M3 10H17" />
      <path d="M3 14.5H17" />
      <rect x="6" y="3.75" width="3" height="3.5" fill="currentColor" />
      <rect x="11.5" y="8.25" width="3" height="3.5" fill="currentColor" />
      <rect x="7.5" y="12.75" width="3" height="3.5" fill="currentColor" />
    </svg>
  );
}

export function PlayIcon({ className = "w-4 h-4" }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true" className={className}>
      <path d="M4 2.5L13.5 8L4 13.5V2.5Z" />
    </svg>
  );
}

export function StopIcon({ className = "w-4 h-4" }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true" className={className}>
      <rect x="3.5" y="3.5" width="9" height="9" />
    </svg>
  );
}

export function ResetIcon({ className = "w-4 h-4" }: IconProps) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="square"
      aria-hidden="true"
      className={className}
    >
      <path d="M13 8A5 5 0 1 1 11.4 4.3" />
      <path d="M12.5 2V5H9.5" />
    </svg>
  );
}

export function DownloadIcon({ className = "w-4 h-4" }: IconProps) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="square"
      aria-hidden="true"
      className={className}
    >
      <path d="M8 2.5V10.5" />
      <path d="M5 7.75L8 10.75L11 7.75" />
      <path d="M3 13.5H13" />
    </svg>
  );
}

export function UploadIcon({ className = "w-4 h-4" }: IconProps) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="square"
      aria-hidden="true"
      className={className}
    >
      <path d="M8 10.5V2.5" />
      <path d="M5 5.25L8 2.25L11 5.25" />
      <path d="M3 13.5H13" />
    </svg>
  );
}

export function ThemeSunIcon({ className = "w-4 h-4" }: IconProps) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="square"
      aria-hidden="true"
      className={className}
    >
      <circle cx="8" cy="8" r="3" />
      <path d="M8 1.5V3M8 13V14.5M1.5 8H3M13 8H14.5M3.4 3.4L4.5 4.5M11.5 11.5L12.6 12.6M12.6 3.4L11.5 4.5M4.5 11.5L3.4 12.6" />
    </svg>
  );
}

export function ThemeMoonIcon({ className = "w-4 h-4" }: IconProps) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="square"
      aria-hidden="true"
      className={className}
    >
      <path d="M13 9.7A5.2 5.2 0 1 1 6.3 3a4.3 4.3 0 0 0 6.7 6.7Z" />
    </svg>
  );
}

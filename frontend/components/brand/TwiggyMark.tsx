export function TwiggyMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 36 36"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className={className}
    >
      <rect width="36" height="36" rx="10" fill="#D9482C" />
      {/* Cloche dome + subtle spark */}
      <path
        d="M9.5 22.5C9.5 17.8056 13.3056 14 18 14C22.6944 14 26.5 17.8056 26.5 22.5"
        stroke="#FAF7F2"
        strokeWidth="2.1"
        strokeLinecap="round"
      />
      <path
        d="M8 22.75H28"
        stroke="#FAF7F2"
        strokeWidth="2.1"
        strokeLinecap="round"
      />
      <path
        d="M12 25.75H24"
        stroke="#FAF7F2"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeOpacity="0.85"
      />
      <path
        d="M18 8.75L18.95 10.8L21 11.75L18.95 12.7L18 14.75L17.05 12.7L15 11.75L17.05 10.8L18 8.75Z"
        fill="#FAF7F2"
      />
    </svg>
  );
}

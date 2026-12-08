import { NavLink } from "react-router";

declare global {
  interface Window {
    matchHistoryTitleBar?: true;
  }
}

export function DesktopTitleBar() {
  if (!window.matchHistoryTitleBar) return null;
  return (
    <div className="desktop-title-bar">
      <div className="desktop-title-area">
        <img src="/assets/app-icon-32.png" width={16} height={16} alt="" />
        <span>Match History</span>
        <NavLink
          to="/settings.html"
          className="desktop-title-settings"
          aria-label="Settings"
          title="Settings"
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M10 3h4l.5 2.3 1.5.6 2-1.3 2.4 2.4-1.3 2 .6 1.5 2.3.5v3l-2.3.5-.6 1.5 1.3 2-2.4 2.4-2-1.3-1.5.6-.5 2.3h-4l-.5-2.3-1.5-.6-2 1.3-2.4-2.4 1.3-2-.6-1.5L2 14v-3l2.3-.5.6-1.5-1.3-2L6 4.6l2 1.3 1.5-.6L10 3Z" />
            <circle cx="12" cy="12.5" r="3" />
          </svg>
        </NavLink>
      </div>
    </div>
  );
}

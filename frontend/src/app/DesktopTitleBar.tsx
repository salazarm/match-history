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
        <NavLink to="/settings.html" className="desktop-title-settings">
          Settings
        </NavLink>
      </div>
    </div>
  );
}

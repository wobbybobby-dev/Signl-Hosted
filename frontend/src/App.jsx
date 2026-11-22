import { useEffect, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useMatch } from "react-router-dom";
import { api } from "./api";
import Login from "./pages/Login";
import Home from "./pages/Home";
import Audience from "./pages/Audience";
import Create from "./pages/Create";
import Verdict from "./pages/Verdict";
import Analysis from "./pages/Analysis";
import Plan from "./pages/Plan";
import Chat from "./pages/Chat";
import BestTimes from "./pages/BestTimes";
import Hashtags from "./pages/Hashtags";
import Trends from "./pages/Trends";
import Discover from "./pages/Discover";
import Applicants from "./pages/Applicants";
import Settings from "./pages/Settings";
import Portfolio from "./pages/Portfolio";
import Brands from "./pages/Brands";
import Forecast from "./pages/Forecast";
import Thumbnails from "./pages/Thumbnails";
import { Avatar, Loading, Logo } from "./components/ui";
import { moreLinks } from "./nav";

function Wrap({ children }) {
  return (
    <div className="px-4 lg:px-10 pt-4 lg:pt-8 pb-28 lg:pb-12 lg:max-w-5xl">
      <button onClick={() => window.history.back()} className="text-ink-2 text-sm mb-3 hover:text-ink transition">← Back</button>
      <div className="stagger-deep">{children}</div>
    </div>
  );
}

// Main tabs differ by account type: creators plan and post, brands find and review creators.
const TABS = {
  creator: [
    { to: "/", label: "Home" },
    { to: "/create", label: "Create" },
    { to: "/apply", label: "Apply" },
    { to: "/plan", label: "Plan" },
    { to: "/chat", label: "Chat" },
  ],
  brand: [
    { to: "/", label: "Home" },
    { to: "/discover", label: "Find creators" },
    { to: "/applicants", label: "Applicants" },
    { to: "/create", label: "Create" },
    { to: "/chat", label: "Chat" },
  ],
};

function useActive() {
  const { pathname } = useLocation();
  return (t) => (t.to === "/" ? pathname === "/" || pathname.startsWith("/post/") : pathname.startsWith(t.to));
}

function BottomNav({ user }) {
  const tabs = TABS[user.role] || TABS.creator;
  const active = useActive();
  const { pathname } = useLocation();
  return (
    <nav className={`lg:hidden fixed bottom-0 left-1/2 -translate-x-1/2 w-full max-w-[440px] bg-[#1a1028]/80 backdrop-blur-xl border-t border-white/10 grid z-20 ${tabs.length === 5 ? "grid-cols-5" : "grid-cols-4"}`}>
      {tabs.map((t) => (
        <NavLink key={t.to} to={t.to}
          className={`relative py-3.5 text-center transition-colors ${tabs.length === 5 ? "text-xs" : "text-sm"} ${active(t) ? "text-accent font-semibold" : "text-ink-2 hover:text-ink"}`}>
          {active(t) && <span key={pathname} className="absolute top-0 left-3 right-3 h-[3px] rounded-b grad underline-in" />}
          {t.label}
        </NavLink>
      ))}
    </nav>
  );
}

function Sidebar({ user, onLogout }) {
  const tabs = TABS[user.role] || TABS.creator;
  const active = useActive();
  const { pathname } = useLocation();
  return (
    <aside className="hidden lg:flex flex-col w-64 shrink-0 h-screen sticky top-0 border-r border-white/8 bg-[#160c22]/70 backdrop-blur-xl px-4 py-6 gap-6">
      <Link to="/" className="px-2"><Logo /></Link>
      <nav className="flex flex-col gap-1">
        {tabs.map((t) => (
          <NavLink key={t.to} to={t.to}
            className={`relative px-3 py-2.5 rounded-xl text-sm transition-colors ${active(t) ? "bg-white/8 text-ink font-semibold" : "text-ink-2 hover:text-ink hover:bg-white/5"}`}>
            {active(t) && <span key={pathname} className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r grad" />}
            {t.label}
          </NavLink>
        ))}
      </nav>
      <div className="flex-1 overflow-y-auto -mx-1 px-1">
        <div className="text-xs text-ink-3 px-3 mb-2">More</div>
        <div className="flex flex-col gap-0.5">
          {moreLinks(user).map(([to, label]) => (
            <NavLink key={to} to={to} target={to.startsWith("/p/") ? "_blank" : undefined}
              className={({ isActive }) => `px-3 py-1.5 rounded-lg text-sm transition-colors ${isActive ? "text-ink bg-white/5" : "text-ink-3 hover:text-ink hover:bg-white/5"}`}>
              {label}
            </NavLink>
          ))}
        </div>
      </div>
      <div className="flex items-center gap-3 px-2 pt-4 border-t border-white/8">
        <Avatar user={user} size={36} />
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium truncate">@{user.username}</div>
          <button onClick={onLogout} className="text-xs text-ink-3 hover:text-ink">Log out</button>
        </div>
      </div>
    </aside>
  );
}

function PageFade({ children }) {
  const { pathname } = useLocation();
  return <div key={pathname} className="page-enter">{children}</div>;
}

export default function App() {
  const [user, setUser] = useState(undefined);
  const [config, setConfig] = useState(null);
  const publicPortfolio = useMatch("/p/:username");

  useEffect(() => {
    api.get("/api/auth/me").then(setUser).catch(() => setUser(null));
    api.get("/api/config").then(setConfig).catch(() => {});
  }, []);

  if (publicPortfolio) return <Portfolio username={publicPortfolio.params.username} />;
  if (user === undefined) return <Loading />;
  if (!user) return <Login config={config} onLogin={setUser} />;

  const logout = async () => {
    await api.post("/api/auth/logout");
    setUser(null);
  };
  const isBrand = user.role === "brand";

  return (
    <div className="min-h-screen lg:flex">
      <Sidebar user={user} onLogout={logout} />
      <main className="flex-1 min-w-0">
        <div className="mx-auto max-w-[440px] lg:max-w-[1200px] min-h-screen relative max-lg:border-x max-lg:border-white/5 max-lg:bg-[#140b1f]/40">
          <PageFade>
            <Routes>
              <Route path="/" element={<Home user={user} />} />
              <Route path="/audience" element={<Audience />} />
              <Route path="/post/:id" element={<Analysis />} />
              <Route path="/create" element={<Create config={config} />} />
              <Route path="/create/verdict" element={<Verdict />} />
              <Route path="/plan" element={<Plan />} />
              <Route path="/chat" element={<Chat config={config} />} />
              <Route path="/forecast" element={<Forecast />} />
              <Route path="/thumbnails" element={<Thumbnails />} />
              <Route path="/best-times" element={<Wrap><BestTimes /></Wrap>} />
              <Route path="/hashtags" element={<Wrap><Hashtags /></Wrap>} />
              <Route path="/trends" element={<Wrap><Trends user={user} /></Wrap>} />
              <Route path="/discover" element={isBrand ? <Wrap><Discover user={user} /></Wrap> : <Navigate to="/" />} />
              <Route path="/applicants" element={isBrand ? <Applicants /> : <Navigate to="/" />} />
              <Route path="/apply" element={!isBrand ? <Brands user={user} /> : <Navigate to="/" />} />
              <Route path="/brands" element={<Navigate to="/apply" />} />
              <Route path="/settings" element={<Wrap><Settings user={user} onUpdate={setUser} onLogout={logout} /></Wrap>} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </PageFade>
        </div>
      </main>
      <BottomNav user={user} />
    </div>
  );
}

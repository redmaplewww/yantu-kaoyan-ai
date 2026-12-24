import { useEffect, useState } from "react";
import ShellLayout from "./components/ShellLayout";
import DeskTodayView from "./views/DeskTodayView";
import ProfileSettingsView from "./views/ProfileSettingsView";
import MacroPlanView from "./views/MacroPlanView";
import MathWorkshopView from "./views/MathWorkshopView";
import EnglishWorkshopView from "./views/EnglishWorkshopView";
import PoliticsWorkshopView from "./views/PoliticsWorkshopView";
import MajorWorkshopView from "./views/MajorWorkshopView";
import MockExamView from "./views/MockExamView";
import ReexamAdjustView from "./views/ReexamAdjustView";
import KnowledgeBaseView from "./views/KnowledgeBaseView";
import GlassBoxMemoryView from "./views/GlassBoxMemoryView";

type ViewId =
  | "desk"
  | "profile"
  | "macro"
  | "math"
  | "english"
  | "politics"
  | "major"
  | "mockexam"
  | "reexam"
  | "kb"
  | "glassbox";

const VIEW_IDS: ViewId[] = [
  "desk",
  "profile",
  "macro",
  "math",
  "english",
  "politics",
  "major",
  "mockexam",
  "reexam",
  "kb",
  "glassbox",
];

function readStoredTheme(): "light" | "dark" {
  try {
    const saved = window.localStorage.getItem("yantu.theme");
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    /* 忽略存储不可用 */
  }
  return "light";
}

function readStoredView(): ViewId {
  try {
    const saved = window.localStorage.getItem("yantu.view") as ViewId | null;
    if (saved && VIEW_IDS.includes(saved)) return saved;
  } catch {
    /* 忽略存储不可用 */
  }
  return "desk";
}

export default function App() {
  const [view, setView] = useState<ViewId>(readStoredView);
  const [theme, setTheme] = useState<"light" | "dark">(readStoredTheme);
  const [focusMode, setFocusMode] = useState(false);
  const [tutorOpen, setTutorOpen] = useState(false);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem("yantu.theme", theme);
    } catch {
      /* 忽略存储不可用 */
    }
  }, [theme]);

  useEffect(() => {
    try {
      window.localStorage.setItem("yantu.view", view);
    } catch {
      /* 忽略存储不可用 */
    }
  }, [view]);

  const renderView = () => {
    switch (view) {
      case "profile":
        return <ProfileSettingsView />;
      case "macro":
        return <MacroPlanView />;
      case "math":
        return <MathWorkshopView />;
      case "english":
        return <EnglishWorkshopView />;
      case "politics":
        return <PoliticsWorkshopView />;
      case "major":
        return <MajorWorkshopView />;
      case "mockexam":
        return <MockExamView />;
      case "reexam":
        return <ReexamAdjustView />;
      case "kb":
        return <KnowledgeBaseView />;
      case "glassbox":
        return <GlassBoxMemoryView />;
      case "desk":
      default:
        return <DeskTodayView />;
    }
  };

  return (
    <ShellLayout
      view={view}
      onNavigate={(id) => setView(id as ViewId)}
      theme={theme}
      onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
      focusMode={focusMode}
      onToggleFocus={() => setFocusMode((v) => !v)}
      tutorOpen={tutorOpen}
      onToggleTutor={() => setTutorOpen((v) => !v)}
      onOpenTutor={() => setTutorOpen(true)}
      onCloseTutor={() => setTutorOpen(false)}
    >
      {renderView()}
    </ShellLayout>
  );
}

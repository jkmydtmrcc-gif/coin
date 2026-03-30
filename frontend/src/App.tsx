import { useEffect, useState } from "react";
import { Dashboard } from "@/components/Dashboard";

export default function App() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));

  useEffect(() => {
    if (dark) {
      document.documentElement.classList.add("dark");
      document.documentElement.classList.remove("light");
    } else {
      document.documentElement.classList.remove("dark");
      document.documentElement.classList.add("light");
    }
  }, [dark]);

  return <Dashboard dark={dark} onToggleTheme={() => setDark((d) => !d)} />;
}

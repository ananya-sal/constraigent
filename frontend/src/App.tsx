import { Routes, Route } from "react-router-dom";
import AppShell from "./components/layout/AppShell";
import Overview from "./pages/Overview";
import Drilldown from "./pages/Drilldown";
import CanonicalDetail from "./pages/CanonicalDetail";
import DraftQueue from "./pages/DraftQueue";
import Exports from "./pages/Exports";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<AppShell />}>
        <Route index element={<Overview />} />
        <Route path="drilldown/:tag/:subtag" element={<Drilldown />} />
        <Route
          path="drilldown/:tag/:subtag/canonical/:canonicalId"
          element={<CanonicalDetail />}
        />
        <Route path="drafts" element={<DraftQueue />} />
        <Route path="exports" element={<Exports />} />
      </Route>
    </Routes>
  );
}

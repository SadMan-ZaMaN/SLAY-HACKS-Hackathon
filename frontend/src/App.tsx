import { Shell } from "./components/Shell";
import { usePath } from "./lib/route";
import { MorningPlan } from "./pages/MorningPlan";
import { ThisHour } from "./pages/ThisHour";

export function App() {
  const path = usePath();
  return <Shell path={path}>{path === "/hour" ? <ThisHour /> : <MorningPlan />}</Shell>;
}

import { Shell } from "./components/Shell";
import { usePath } from "./lib/route";
import { MorningPlan } from "./pages/MorningPlan";
import { Order } from "./pages/Order";
import { Safeguards } from "./pages/Safeguards";
import { ThisHour } from "./pages/ThisHour";

export function App() {
  const path = usePath();
  const page = path === "/hour" ? <ThisHour /> : path === "/order" ? <Order /> : path === "/safeguards" ? <Safeguards /> : <MorningPlan />;
  return <Shell path={path}>{page}</Shell>;
}

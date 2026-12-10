import { Shell } from "./components/Shell";
import { usePath } from "./lib/route";
import { MorningPlan } from "./pages/MorningPlan";
import { Order } from "./pages/Order";
import { ThisHour } from "./pages/ThisHour";

export function App() {
  const path = usePath();
  const page = path === "/hour" ? <ThisHour /> : path === "/order" ? <Order /> : <MorningPlan />;
  return <Shell path={path}>{page}</Shell>;
}

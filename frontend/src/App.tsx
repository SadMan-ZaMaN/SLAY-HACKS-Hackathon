import { Fragment } from "react";
import { Shell } from "./components/Shell";
import { DemoOn, useDemo } from "./hooks/useDemo";
import { usePath } from "./lib/route";
import { MorningPlan } from "./pages/MorningPlan";
import { Order } from "./pages/Order";
import { Safeguards } from "./pages/Safeguards";
import { ThisHour } from "./pages/ThisHour";

export function App() {
  const path = usePath();
  const { demo, reset } = useDemo();
  const page = path === "/hour" ? <ThisHour /> : path === "/order" ? <Order /> : path === "/safeguards" ? <Safeguards /> : <MorningPlan />;
  return (
    <Shell path={path} demo={demo.kind === "on" ? demo : null} onResetDemo={reset}>
      {demo.kind === "opening" ? (
        // On the demo, the first visit of a day builds it (about a second); pages load after, so they see it
        <div className="h-40 w-72 max-w-full animate-pulse bg-wash" aria-busy="true" />
      ) : (
        // A new round after a reset: the page starts again and loads the fresh demo
        <DemoOn value={demo.kind === "on"}>
          <Fragment key={demo.kind === "on" ? demo.round : "app"}>{page}</Fragment>
        </DemoOn>
      )}
    </Shell>
  );
}

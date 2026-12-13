import { Fragment } from "react";
import { Notice } from "./components/Notice";
import { PageSkeleton } from "./components/PageSkeleton";
import { RetryButton } from "./components/RetryButton";
import { Shell } from "./components/Shell";
import { DemoOn, useDemo } from "./hooks/useDemo";
import { useText } from "./lib/i18n";
import { usePath } from "./lib/route";
import { MorningPlan } from "./pages/MorningPlan";
import { Order } from "./pages/Order";
import { Safeguards } from "./pages/Safeguards";
import { ThisHour } from "./pages/ThisHour";

const TEXT = { en: { cantOpen: "Can't open LineSathi" }, bn: { cantOpen: "LineSathi খোলা যাচ্ছে না" } };

export function App() {
  const path = usePath();
  const { demo, reset, retry } = useDemo();
  const t = useText(TEXT);
  const page = path === "/hour" ? <ThisHour /> : path === "/order" ? <Order /> : path === "/safeguards" ? <Safeguards /> : <MorningPlan />;
  return (
    <Shell path={path} demo={demo.kind === "on" ? demo : null} onResetDemo={reset}>
      {demo.kind === "opening" ? (
        // On the demo, the first visit of a day builds it (about a second); pages load after, so they see it
        <PageSkeleton />
      ) : demo.kind === "failed" ? (
        <Notice title={t.cantOpen} action={<RetryButton onClick={retry} />}>
          {demo.message}
        </Notice>
      ) : (
        // A new round after a reset: the page starts again and loads the fresh demo
        <DemoOn value={demo.kind === "on"}>
          <Fragment key={demo.kind === "on" ? demo.round : "app"}>{page}</Fragment>
        </DemoOn>
      )}
    </Shell>
  );
}

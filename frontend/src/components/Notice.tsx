import type { ReactNode } from "react";

/** A calm message for something the user needs to act on: a chalk-red rule and a plain title, no alarm. */
export function Notice({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div role="alert" className="border-l-2 border-alert bg-alert-soft px-5 py-4">
      <p className="text-[20px] leading-tight font-semibold font-stretch-[90%]">{title}</p>
      <div className="mt-1 text-[15px]">{children}</div>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

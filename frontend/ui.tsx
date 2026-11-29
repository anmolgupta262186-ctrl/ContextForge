import type { ReactNode } from "react";
import { CircleAlert, CircleCheck, LoaderCircle, type LucideIcon } from "lucide-react";

export function Logo({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 42" aria-hidden="true">
      <path d="M20 2 37 12v19L20 41 3 31V12Z M3 12l17 10 17-10 M20 22v19"
        fill="none" stroke="currentColor" strokeWidth="2" />
      {[[3, 12], [20, 22], [37, 12]].map(([x, y]) =>
        <circle key={x} cx={x} cy={y} r="3" fill="currentColor" />)}
    </svg>
  );
}

export function Empty({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return <div className="empty">
    <span className="empty-icon"><Icon size={22} /></span>
    <h3>{title}</h3>
    {children && <p>{children}</p>}
  </div>;
}

export function Feedback({ error, notice, busy }: { error: string; notice: string; busy: string }) {
  return <>
    {error && <p className="feedback error" role="alert"><CircleAlert size={17} />{error}</p>}
    {notice && <p className="feedback success" role="status"><CircleCheck size={17} />{notice}</p>}
    {busy && <p className="feedback pending" role="status"><LoaderCircle className="spinner" size={17} />{busy}</p>}
  </>;
}

export function dateLabel(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

export const number = new Intl.NumberFormat();

export function Stat({ label, children }: { label: string; children: ReactNode }) {
  return <div className="stat"><dt>{label}</dt><dd>{children}</dd></div>;
}

/**
 * /privacy: the privacy policy, for the website and the app alike.
 *
 * The words are in src/content/privacy.json, which the mobile app copies for
 * its own privacy screen (mobile/scripts/sync-policy-text.mjs), so the two
 * never say different things. This page only lays them out.
 *
 * Until `contact` in that file is a real, monitored address, the page says
 * the policy is not finished rather than printing a placeholder as if it
 * were real: a privacy policy is a promise that someone answers.
 */

import type {Metadata} from "next";
import Link from "next/link";
import {LockKeyhole, ShieldCheck} from "lucide-react";

import {BrandShards} from "@/components/BrandShards";
import {fill, PRIVACY, shows, type PrivacyBlock} from "@/content/privacy";
import {BRAND} from "@/lib/brand";

const VALUES = {brand: BRAND, contact: PRIVACY.contact, updated: PRIVACY.updated};

export const metadata: Metadata = {
  title: PRIVACY.title,
  description: `How ${BRAND} collects, uses and protects your personal information, on the website and in the app.`,
  alternates: {canonical: "/privacy"},
};

function Section({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="scroll-mt-24">
      <h2 id={id} className="text-xl font-bold tracking-tight sm:text-2xl">
        {title}
      </h2>
      <div className="mt-3 space-y-3 text-sm leading-7 text-[var(--color-foreground)]/85 sm:text-base">
        {children}
      </div>
    </section>
  );
}

function DataTable({rows}: {rows: readonly (readonly [string, string])[]}) {
  return (
    <div className="overflow-hidden rounded-2xl border border-[var(--color-border)]">
      <table className="w-full text-left text-sm">
        <tbody>
          {rows.map(([what, why], index) => (
            <tr
              key={what}
              className={index > 0 ? "border-t border-[var(--color-border)]" : undefined}
            >
              <th scope="row" className="w-2/5 bg-[var(--color-muted)]/40 p-3 align-top font-semibold">
                {what}
              </th>
              <td className="p-3 align-top leading-6">{why}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Lead({lead}: {lead?: string}) {
  return lead ? <strong>{lead} </strong> : null;
}

function Block({block}: {block: PrivacyBlock}) {
  switch (block.kind) {
    case "p":
      return (
        <p>
          <Lead lead={block.lead} />
          {fill(block.text, VALUES)}
        </p>
      );
    case "note":
      return (
        <p
          className={
            block.warn
              ? "rounded-xl border border-[var(--color-warn)]/30 bg-[var(--color-warn-bg)] p-3"
              : "rounded-xl border border-[var(--color-border)] bg-[var(--color-muted)]/40 p-3"
          }
        >
          <Lead lead={block.lead} />
          {fill(block.text, VALUES)}
        </p>
      );
    case "h":
      return <h3 className="pt-2 font-semibold">{block.text}</h3>;
    case "rows":
      return <DataTable rows={block.rows} />;
    case "list":
      return (
        <ul className="space-y-2">
          {block.items.map((item) => (
            <li key={item.lead} className="flex items-start gap-2">
              <LockKeyhole aria-hidden="true" className="mt-1.5 size-3.5 shrink-0" />
              <span>
                <strong>{item.lead}</strong> {item.text}
              </span>
            </li>
          ))}
        </ul>
      );
  }
}

export default function PrivacyPage() {
  return (
    <>
      <section className="band relative isolate overflow-hidden">
        <BrandShards className="pointer-events-none absolute -bottom-10 right-0 h-[14rem] w-[18rem] opacity-40" />
        <div className="app-shell relative z-10 py-10 sm:py-14">
          <span className="badge border-white/20 bg-white/10 text-white/80 backdrop-blur-sm">
            <ShieldCheck aria-hidden="true" className="size-3.5" />
            {PRIVACY.eyebrow}
          </span>
          <h1 className="mt-4 max-w-3xl text-3xl font-bold leading-[1.1] tracking-[-0.03em] text-white sm:text-4xl">
            {PRIVACY.title}
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-white/70 sm:text-base">
            {fill(PRIVACY.intro, VALUES)} Last updated {PRIVACY.updated}.
          </p>
        </div>
      </section>

      <div className="app-shell max-w-3xl space-y-10 py-10 sm:py-14">
        {PRIVACY.contact ? null : (
          <div
            role="alert"
            className="rounded-2xl border border-[var(--color-warn)]/30 bg-[var(--color-warn-bg)] p-4 text-sm leading-6"
          >
            <p className="font-semibold text-[var(--color-warn)]">{PRIVACY.unfinished.title}</p>
            <p className="mt-1">{PRIVACY.unfinished.body}</p>
          </div>
        )}

        {PRIVACY.sections.map((section) => (
          <Section key={section.id} id={section.id} title={section.title}>
            {section.blocks.filter((block) => shows(block)).map((block, index) => (
              <Block key={index} block={block} />
            ))}
          </Section>
        ))}

        <div className="border-t border-[var(--color-border)] pt-6">
          <Link
            href="/training"
            className="text-sm font-semibold text-[var(--color-brand)] hover:underline"
          >
            Back to finding training
          </Link>
        </div>
      </div>
    </>
  );
}

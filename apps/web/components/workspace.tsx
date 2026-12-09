"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { ArrowRight, ChevronsUpDown, LogOut, Menu, Shield, X } from "lucide-react";
import { z } from "zod";
import { ApiError, api, type Profile } from "@/lib/api";
import { navigation } from "@/lib/navigation";
import { Button } from "@/components/ui/button";
import { Dashboard } from "@/components/dashboard";
import { Section } from "@/components/sections";

export function Workspace({ slug }: { slug: string }) {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: {
    staleTime: 20_000, retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 1,
  } } }));
  return <QueryClientProvider client={client}><Shell slug={slug} /></QueryClientProvider>;
}

function Brand() {
  return <div className="brand"><div className="brand-mark"><Shield size={21} strokeWidth={1.8} /></div>
    <div><strong>FinShield <span>AI</span></strong><small>Risk Intelligence</small></div></div>;
}

function WorkspaceNavigation({ slug, permissions, onClose }: {
  slug: string;
  permissions: string[];
  onClose?: () => void;
}) {
  return <>
    <div className="side-brand">
      <Brand />
      {onClose && <button type="button" className="icon-button" onClick={onClose} aria-label="Close menu"><X size={20} /></button>}
    </div>
    <nav className="sidebar-nav" aria-label="Workspace">
      {navigation.map((group) => {
        const items = group.items.filter((item) => permissions.includes(item.permission));
        return items.length > 0 && <div className="nav-group" key={group.label}>
          <p>{group.label}</p>
          {items.map(({ slug: link, title, icon: Icon }) => <Link key={link} onClick={onClose}
            className={slug === link ? "nav-link selected" : "nav-link"} aria-current={slug === link ? "page" : undefined}
            href={"/" + link}><Icon size={17} strokeWidth={1.7} aria-hidden="true" />{title}</Link>)}
        </div>;
      })}
    </nav>
  </>;
}

const loginSchema = z.object({ email: z.email(), password: z.string().min(1).max(256) });

function SignIn() {
  const client = useQueryClient();
  const form = useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema) });
  const mutation = useMutation({
    mutationFn: (body: z.infer<typeof loginSchema>) => api("/auth/login", { method: "POST", body }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["me"] }),
  });
  return <main className="signin">
    <div className="signin-banner"><Brand /><div><p className="eyebrow">Financial risk intelligence</p><h1>See risk.<br />Follow the evidence.</h1>
      <p>Investigate fraud, cyber signals, and compliance evidence from one workspace.</p></div>
      <p className="muted">Independent open-source reference implementation</p>
    </div>
    <div className="signin-form"><form onSubmit={form.handleSubmit((values) => mutation.mutate(values))}>
      <h2>Sign in to your workspace</h2>
      <p className="subtle">Use the account provisioned by your FinShield administrator.</p>
      <label>Email<input autoComplete="username" type="email" {...form.register("email")} /></label>
      {form.formState.errors.email && <p role="alert">Enter a valid email address.</p>}
      <label>Password<input autoComplete="current-password" type="password" {...form.register("password")} /></label>
      {mutation.error && <p className="error" role="alert">{mutation.error.message}</p>}
      <Button disabled={mutation.isPending} type="submit">{mutation.isPending ? "Signing in…" : "Sign in"}<ArrowRight size={16} /></Button>
      <p className="small subtle">FinShield AI is independent and is not affiliated with, endorsed by, or operated by the Reserve Bank of India or the Government of India.</p>
    </form></div>
  </main>;
}

function Shell({ slug }: { slug: string }) {
  const client = useQueryClient();
  const drawer = useRef<HTMLDialogElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 901px)");
    const closeOnDesktop = () => {
      if (desktop.matches && drawer.current?.open) drawer.current.close();
    };
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, []);
  const current = useQuery({ queryKey: ["me"], queryFn: () => api<Profile>("/auth/me") });
  const logout = useMutation({
    mutationFn: () => api("/auth/logout", { method: "POST", profile: current.data }),
    onSuccess: () => { client.clear(); void current.refetch(); },
  });
  if (current.isPending) return <main className="center">Loading workspace…</main>;
  if (current.error && !(current.error instanceof ApiError && current.error.status === 401)) {
    return <main className="center"><p role="alert">{current.error.message}</p><Button onClick={() => current.refetch()}>Retry</Button></main>;
  }
  const profile = current.data;
  if (!profile || current.error) return <SignIn />;
  const active = navigation.flatMap((group) => group.items).find((item) => item.slug === slug)!;
  const allowed = profile.permissions.includes(active.permission);
  const identity = profile.email.split("@")[0];
  const initials = identity.split(/[._-]+/).map((part) => part[0] || "").join("").slice(0, 2).toUpperCase();
  return <div className="shell">
    <a href="#main" className="skip">Skip to content</a>
    <aside className="sidebar"><WorkspaceNavigation slug={slug} permissions={profile.permissions} /></aside>
    <dialog ref={drawer} id="workspace-navigation" className="navigation-drawer" aria-label="Workspace navigation"
      onClose={() => setMenuOpen(false)} onClick={(event) => {
        if (event.target === event.currentTarget) event.currentTarget.close();
      }}>
      <WorkspaceNavigation slug={slug} permissions={profile.permissions} onClose={() => drawer.current?.close()} />
    </dialog>
    <div className="workspace">
      <header className="topbar">
        <div className="crumb"><button type="button" className="icon-button mobile-only" aria-label="Open menu"
          aria-haspopup="dialog" aria-controls="workspace-navigation" aria-expanded={menuOpen} onClick={() => {
            drawer.current?.showModal();
            setMenuOpen(true);
          }}><Menu size={21} /></button>
          <span>Workspace</span><span className="slash">/</span><strong>{active.title}</strong></div>
        <details className="profile"><summary aria-label="Account menu"><span className="avatar">{initials}</span>
          <span className="profile-name"><strong>{identity.replace(/[._-]/g, " ")}</strong><small>{profile.role.replaceAll("_", " ").toLowerCase()}</small></span><ChevronsUpDown size={14} /></summary>
          <div className="profile-menu"><p>{profile.email}</p><Button variant="outline" onClick={() => logout.mutate()} disabled={logout.isPending}><LogOut size={16} /> Sign out</Button>
            {logout.error && <p role="alert">{logout.error.message}</p>}</div></details>
      </header>
      <main id="main" className="main" tabIndex={-1}>
        {!allowed ? <div className="panel empty"><h1>Access restricted</h1><p>Your role cannot open this page.</p><Link href="/">Return to dashboard</Link></div>
          : slug ? <Section slug={slug} title={active.title} profile={profile} /> : <Dashboard profile={profile} />}
        <footer className="main-footer">FinShield AI · Independent open-source reference implementation. No RBI, Government of India, or financial institution affiliation.</footer>
      </main>
    </div>
  </div>;
}

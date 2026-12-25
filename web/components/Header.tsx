import Link from "next/link";
import SignOutButton from "./SignOutButton";

export default function Header() {
  return (
    <header className="sticky top-0 z-10 border-b border-zinc-800 bg-zinc-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-4xl items-center justify-between gap-3 px-4 py-3">
        <div className="flex min-w-0 items-center gap-4 sm:gap-5">
          <Link href="/" className="flex shrink-0 items-center gap-2" aria-label="GTA 6 News Radar home">
            <span className="text-lg" aria-hidden="true">📡</span>
            <span className="hidden font-semibold tracking-tight sm:inline">GTA 6 News Radar</span>
          </Link>
          {/* Scrolls sideways on narrow phones instead of wrapping */}
          <nav
            aria-label="Main"
            className="-my-2 flex items-center gap-4 overflow-x-auto whitespace-nowrap py-2 text-sm text-zinc-400"
          >
            <Link href="/" className="hover:text-zinc-100">Feed</Link>
            <Link href="/ideas" className="hover:text-zinc-100">Ideas</Link>
            <Link href="/secrets" className="hover:text-zinc-100">Secrets</Link>
            <Link href="/glitches" className="hover:text-zinc-100">Glitches</Link>
            <Link href="/trending" className="hover:text-zinc-100">Trending</Link>
            <Link href="/settings" className="hover:text-zinc-100">Settings</Link>
          </nav>
        </div>
        <SignOutButton />
      </div>
    </header>
  );
}

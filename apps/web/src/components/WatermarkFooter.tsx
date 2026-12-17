export function WatermarkFooter({ compact = false }: { compact?: boolean }) {
  if (compact) {
    return (
      <footer
        data-watermark="engineering-credits"
        className="mt-10 pt-5 border-t border-slate-200/70 text-center select-none"
      >
        <p className="text-[11px] tracking-wide text-slate-400">
          <span className="font-mono uppercase tracking-[0.12em] text-slate-400/90 mr-1.5">Engineered by:</span>
          <span className="font-medium text-slate-500">
            Zeeshan Sanaullah, Syed Kumail Raza, Ghania Rahat
          </span>
        </p>
      </footer>
    )
  }

  return (
    <footer
      data-watermark="engineering-credits"
      className="max-w-6xl w-full mx-auto px-8 pb-6 pt-4 mt-8 border-t border-slate-200/70 flex flex-wrap items-center justify-between gap-3 text-[11px] text-slate-400 select-none"
    >
      <span className="tracking-wide">PeopleOS · Privacy-First HR Platform</span>
      <span className="tracking-wide">
        <span className="font-mono uppercase tracking-[0.12em] text-slate-400/90 mr-1.5">Engineered by:</span>
        <span className="font-medium text-slate-500">
          Zeeshan Sanaullah, Syed Kumail Raza, Ghania Rahat
        </span>
      </span>
    </footer>
  )
}

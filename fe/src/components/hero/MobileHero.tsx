import { ReactNode } from "react";
import { cn } from "../../lib/cn";

interface Props {
	title: ReactNode;
	/** round icon buttons on the right (IconButton variant "glass" / "white") */
	actions?: ReactNode;
	/** leading element (avatar or back button) */
	leading?: ReactNode;
	/** summary under the title: month switcher, money in / out, net worth ... */
	children?: ReactNode;
	className?: string;
}

/** Compact gradient header for phone pages (rounded bottom). */
export function MobileHero({ title, actions, leading, children, className }: Props) {
	return (
		<header
			className={cn(
				"relative isolate overflow-hidden rounded-b-[28px] bg-hero px-5 pb-6 pt-[calc(env(safe-area-inset-top)+20px)] text-hero-fg",
				className,
			)}
		>
			<span
				aria-hidden
				className='pointer-events-none absolute -right-16 -top-16 -z-10 h-56 w-56 rounded-full bg-white/5'
			/>
			<div className='flex items-center gap-3'>
				{leading}
				<h1 className='min-w-0 flex-1 truncate font-display text-xl font-semibold'>{title}</h1>
				{actions && <div className='flex shrink-0 items-center gap-2'>{actions}</div>}
			</div>
			{children && <div className='mt-5'>{children}</div>}
		</header>
	);
}

export default MobileHero;

import { ReactNode } from "react";
import { cn } from "../../lib/cn";

interface Props {
	/** page title (h1) */
	title?: ReactNode;
	/** small text above the title, e.g. "Good evening, Keval" */
	eyebrow?: ReactNode;
	/** text under the title, e.g. "November · 9 days left" */
	subtitle?: ReactNode;
	/** key numbers - usually <HeroStat/>s */
	stats?: ReactNode;
	/** buttons on the right (use Button variant "white" / "glass") */
	actions?: ReactNode;
	/** navigation row at the top (TopNav - added with the app shell) */
	nav?: ReactNode;
	/** extra content under the title row (search box, quick actions, month switcher) */
	children?: ReactNode;
	/** leave room at the bottom for cards that overlap the band (use with <OverlapContent/>) */
	overlap?: "none" | "sm" | "md" | "lg";
	/** smaller paddings and title (sub pages, phones) */
	compact?: boolean;
	/** round the bottom corners (phone headers) */
	rounded?: boolean;
	className?: string;
}

const overlapPadding = { none: "pb-8", sm: "pb-16", md: "pb-24", lg: "pb-32" };

/**
 * Option D page header: a gradient band (palette hero-a / b / c) with navigation, title, key numbers
 * and actions. Page content can overlap its bottom edge with <OverlapContent/>.
 */
export function HeroBand({ title, eyebrow, subtitle, stats, actions, nav, children, overlap = "md", compact, rounded, className }: Props) {
	return (
		<header
			className={cn(
				"relative isolate overflow-hidden bg-hero text-hero-fg",
				compact ? "px-4 pt-4 md:px-8 md:pt-5" : "px-4 pt-5 md:px-10 md:pt-6",
				overlapPadding[overlap],
				rounded && "rounded-b-[28px]",
				className,
			)}
		>
			{/* soft light in the corner - decoration only */}
			<span
				aria-hidden
				className='pointer-events-none absolute -right-24 -top-24 -z-10 h-72 w-72 rounded-full bg-white/5 blur-2xl'
			/>
			{nav}
			{(title || eyebrow || subtitle || stats || actions) && (
				<div className={cn("flex flex-wrap items-end justify-between gap-x-6 gap-y-4", nav && (compact ? "mt-5" : "mt-8"))}>
					<div className='min-w-0'>
						{eyebrow && <div className='text-sm text-hero-fg/75'>{eyebrow}</div>}
						{title && (
							<h1
								className={cn(
									"font-display font-semibold leading-tight",
									compact ? "text-xl md:text-2xl" : "text-2xl md:text-[30px]",
									eyebrow && "mt-1",
								)}
							>
								{title}
							</h1>
						)}
						{subtitle && <div className='mt-1 text-sm text-hero-fg/70'>{subtitle}</div>}
						{stats && <div className='mt-5 flex flex-wrap gap-x-8 gap-y-4 md:gap-x-10'>{stats}</div>}
					</div>
					{actions && <div className='flex flex-wrap items-center gap-2'>{actions}</div>}
				</div>
			)}
			{children && <div className={cn(title || stats ? "mt-6" : nav ? "mt-6" : "")}>{children}</div>}
		</header>
	);
}

export default HeroBand;

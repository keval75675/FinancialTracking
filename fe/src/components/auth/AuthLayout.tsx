import { ReactNode, useEffect } from "react";
import { ChartPie, Landmark, Sparkles, Target } from "lucide-react";
import { APP_NAME } from "../../app/routes";
import { BREAKPOINTS, useMediaQuery } from "../../hooks/useMediaQuery";

interface Props {
	/** page heading (h1) */
	title: ReactNode;
	subtitle?: ReactNode;
	children: ReactNode;
	/** under the form, e.g. "New here? Create an account" */
	footer?: ReactNode;
	/** browser tab title, e.g. "Sign in" */
	documentTitle: string;
}

const FEATURES = [
	{ icon: Sparkles, title: "Smart categorisation", text: "Import statements, we sort them" },
	{ icon: Target, title: "Budgets that nudge", text: "Alerts before you overspend" },
	{ icon: ChartPie, title: "Net worth, live", text: "Funds, stocks, FDs, PF and loans" },
];

/** Decorative preview card on the brand panel (not real data). */
function PreviewCard() {
	return (
		<div
			aria-hidden
			className='relative ml-auto w-[300px] rotate-[-4deg] overflow-hidden rounded-[22px] p-5 text-white shadow-pop [background:var(--acc-1)]'
		>
			<span className='pointer-events-none absolute -bottom-12 -right-10 h-36 w-36 rounded-full bg-white/10' />
			<div className='text-xs font-medium text-white/80'>Net worth</div>
			<div className='num mt-1 font-display text-[26px] font-semibold'>₹42,68,540</div>
			<svg
				viewBox='0 0 260 60'
				className='mt-3 h-14 w-full'
			>
				<path
					d='M0 52 L20 48 L40 44 L60 45 L80 38 L100 36 L120 31 L140 32 L160 24 L180 22 L200 16 L220 14 L240 8 L260 4'
					fill='none'
					stroke='rgb(var(--hero-pos))'
					strokeWidth='2.5'
					strokeLinecap='round'
					strokeLinejoin='round'
				/>
			</svg>
		</div>
	);
}

/**
 * Sign in / sign up frame (Option D): on desktop a gradient brand panel on the left and the form on
 * the right; on phones a gradient header with the title above the form. Follows the palette and dark mode.
 */
export function AuthLayout({ title, subtitle, children, footer, documentTitle }: Props) {
	const wide = useMediaQuery(`(min-width: ${BREAKPOINTS.lg}px)`, true);

	useEffect(() => {
		document.title = `${documentTitle} · ${APP_NAME}`;
	}, [documentTitle]);

	const heading = (
		<>
			<h1 className='font-display text-[30px] font-semibold leading-tight lg:text-[32px]'>{title}</h1>
			{subtitle && <p className='mt-2 text-[15px] opacity-80 lg:text-sm lg:text-muted lg:opacity-100'>{subtitle}</p>}
		</>
	);

	return (
		<div className='min-h-screen bg-surface text-fg lg:grid lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]'>
			{wide ? (
				<aside className='relative isolate flex min-h-screen flex-col justify-between overflow-hidden bg-hero p-12 text-hero-fg'>
					<span
						aria-hidden
						className='pointer-events-none absolute -right-24 -top-24 -z-10 h-96 w-96 rounded-full bg-white/5 blur-2xl'
					/>
					<div className='flex items-center gap-3'>
						<span className='grid h-10 w-10 place-items-center rounded-xl bg-white/15'>
							<Landmark
								size={19}
								aria-hidden
							/>
						</span>
						<span className='font-display text-lg font-semibold'>{APP_NAME}</span>
					</div>
					<PreviewCard />
					<div>
						<p className='font-display text-[40px] font-semibold leading-[1.15] xl:text-[44px]'>
							Your money,
							<br />
							beautifully clear.
						</p>
						<p className='mt-4 text-[15px] text-hero-fg/75'>Spending, budgets, loans and investments in one place.</p>
						<ul className='mt-8 space-y-4'>
							{FEATURES.map(({ icon: Icon, title: name, text }) => (
								<li
									key={name}
									className='flex items-center gap-3'
								>
									<span className='grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-white/10 ring-1 ring-white/15'>
										<Icon
											size={18}
											aria-hidden
										/>
									</span>
									<span>
										<span className='block text-sm font-semibold'>{name}</span>
										<span className='block text-[13px] text-hero-fg/70'>{text}</span>
									</span>
								</li>
							))}
						</ul>
					</div>
				</aside>
			) : (
				<header className='relative isolate overflow-hidden rounded-b-[28px] bg-hero px-6 pb-9 pt-[calc(env(safe-area-inset-top)+40px)] text-hero-fg'>
					<span
						aria-hidden
						className='pointer-events-none absolute -right-16 -top-20 -z-10 h-64 w-64 rounded-full bg-white/10'
					/>
					<div className='flex items-center gap-3'>
						<span className='grid h-12 w-12 place-items-center rounded-2xl bg-white/15'>
							<Landmark
								size={22}
								aria-hidden
							/>
						</span>
						<span className='font-display text-base font-semibold'>{APP_NAME}</span>
					</div>
					<div className='mt-7'>{heading}</div>
				</header>
			)}

			<main className='flex justify-center px-6 py-8 lg:items-center lg:px-12 lg:py-12'>
				<div className='w-full max-w-[400px]'>
					{wide && <div className='mb-8'>{heading}</div>}
					{children}
					{footer && <div className='mt-8 text-center text-sm text-muted'>{footer}</div>}
					<p className='mt-10 text-center text-xs text-subtle'>
						© {new Date().getFullYear()} {APP_NAME}
					</p>
				</div>
			</main>
		</div>
	);
}

export default AuthLayout;

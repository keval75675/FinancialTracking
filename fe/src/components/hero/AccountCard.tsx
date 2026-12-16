import { ReactNode } from "react";
import { Nfc } from "lucide-react";
import { cn } from "../../lib/cn";
import { Money } from "../ui/Money";

interface Props {
	name: string;
	balance: number | string | null | undefined;
	/** last 4 digits or a short code */
	mask?: string;
	/** gradient 1-4 (palette based: 1 accent, 2 hero, 3 amber, 4 graphite) */
	variant?: 1 | 2 | 3 | 4;
	/** small text under the balance instead of the mask */
	caption?: ReactNode;
	onClick?: () => void;
	className?: string;
}

const gradients = { 1: "[background:var(--acc-1)]", 2: "[background:var(--acc-2)]", 3: "[background:var(--acc-3)]", 4: "[background:var(--acc-4)]" };

/** Bank-card style tile for an account balance. */
export function AccountCard({ name, balance, mask, variant = 1, caption, onClick, className }: Props) {
	const body = (
		<>
			<span
				aria-hidden
				className='pointer-events-none absolute -bottom-10 -right-10 h-32 w-32 rounded-full bg-white/10'
			/>
			<span className='flex items-center justify-between gap-2 text-[12.5px] font-semibold text-white/85'>
				<span className='truncate'>{name}</span>
				<Nfc
					size={16}
					aria-hidden
				/>
			</span>
			<Money
				value={balance}
				className='mt-5 block font-display text-[22px] font-semibold text-white'
			/>
			<span className='num mt-1 block text-xs text-white/75'>{caption ?? (mask ? `•••• ${mask}` : "\u00a0")}</span>
		</>
	);
	const cls = cn(
		"relative block h-[132px] w-full min-w-[200px] overflow-hidden rounded-[18px] p-4 text-left text-white shadow-card",
		gradients[variant],
		className,
	);
	return onClick ? (
		<button
			type='button'
			onClick={onClick}
			className={cn(cls, "transition hover:-translate-y-0.5 hover:shadow-pop")}
		>
			{body}
		</button>
	) : (
		<div className={cls}>{body}</div>
	);
}

export default AccountCard;

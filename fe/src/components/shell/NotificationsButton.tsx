import { useState } from "react";
import { Link } from "react-router-dom";
import { Bell, CircleCheck, Info, TriangleAlert, CircleAlert } from "lucide-react";
import { cn } from "../../lib/cn";
import { financialOverviewService } from "../../services/financialOverviewService";
import { AttentionItem } from "../../models/financialOverview";
import { describeAttention, getAttentionLink } from "../../utils/financialOverview";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/Popover";
import { SkeletonRows } from "../ui/Skeleton";
import { ErrorState } from "../ui/ErrorState";

const severityStyle = {
	DANGER: { icon: TriangleAlert, cls: "bg-danger/10 text-danger" },
	WARNING: { icon: CircleAlert, cls: "bg-warning/10 text-warning" },
	INFO: { icon: Info, cls: "bg-info/10 text-info" },
};

interface Props {
	/** "band": round glass button on the hero band; "plain" for light surfaces */
	variant?: "band" | "plain";
}

/**
 * Bell → what needs attention (overdue EMIs, maturing FDs, old prices ...). Loaded when opened,
 * so it adds no request to every page.
 */
export function NotificationsButton({ variant = "band" }: Props) {
	const [open, setOpen] = useState(false);
	const [state, setState] = useState<{ loading: boolean; error: string; items: AttentionItem[] | null; asOf?: string }>({
		loading: false,
		error: "",
		items: null,
	});

	const load = async () => {
		setState((s) => ({ ...s, loading: true, error: "" }));
		try {
			const overview = await financialOverviewService.getOverview();
			setState({ loading: false, error: "", items: overview?.attention ?? [], asOf: overview?.as_of });
		} catch {
			setState({ loading: false, error: "Could not load the notifications.", items: null });
		}
	};

	const count = state.items?.length ?? 0;

	return (
		<Popover
			open={open}
			onOpenChange={(o) => {
				setOpen(o);
				if (o && !state.loading) load();
			}}
		>
			<PopoverTrigger asChild>
				<button
					type='button'
					aria-label={count ? `Notifications, ${count} need attention` : "Notifications"}
					title='Notifications'
					className={cn(
						"relative grid h-10 w-10 place-items-center rounded-full transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2",
						variant === "band"
							? "bg-white/10 text-hero-fg hover:bg-white/20 focus-visible:outline-white"
							: "text-muted hover:bg-surface-2 focus-visible:outline-primary",
					)}
				>
					<Bell
						size={18}
						aria-hidden
					/>
					{count > 0 && <span className='absolute right-2 top-2 h-2.5 w-2.5 rounded-full bg-warning ring-2 ring-hero-a' />}
				</button>
			</PopoverTrigger>
			<PopoverContent
				align='end'
				className='w-[min(380px,calc(100vw-24px))] p-0'
			>
				<div className='border-b border-border px-4 py-3'>
					<div className='font-display text-base font-semibold'>Needs attention</div>
					<div className='text-xs text-muted'>EMIs, deposits, PPF and prices</div>
				</div>
				<div className='max-h-[60vh] overflow-y-auto p-2'>
					{state.loading && <SkeletonRows rows={3} />}
					{!state.loading && state.error && (
						<ErrorState
							message={state.error}
							onRetry={load}
							className='border-0 bg-transparent'
						/>
					)}
					{!state.loading && !state.error && state.items?.length === 0 && (
						<div className='flex items-center gap-3 px-3 py-6 text-sm text-muted'>
							<span className='grid h-10 w-10 place-items-center rounded-full bg-success/10 text-success'>
								<CircleCheck size={18} />
							</span>
							All good - nothing needs your attention.
						</div>
					)}
					{!state.loading && !state.error && !!state.items?.length && (
						<ul>
							{state.items.map((attention, index) => {
								const style = severityStyle[attention.severity] || severityStyle.INFO;
								const Icon = style.icon;
								const text = describeAttention(attention, state.asOf);
								return (
									<li key={`${attention.type}-${attention.reference_id || index}`}>
										<Link
											to={getAttentionLink(attention)}
											onClick={() => setOpen(false)}
											className='flex items-start gap-3 rounded-xl px-3 py-2.5 hover:bg-surface-2'
										>
											<span className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-xl", style.cls)}>
												<Icon
													size={16}
													aria-hidden
												/>
											</span>
											<span className='min-w-0'>
												<span className='block text-sm font-semibold text-fg'>{text.title}</span>
												<span className='block text-xs text-muted'>{text.detail}</span>
											</span>
										</Link>
									</li>
								);
							})}
						</ul>
					)}
				</div>
			</PopoverContent>
		</Popover>
	);
}

export default NotificationsButton;

import { FinancialOverview, ReportPeriod } from "../../../models/financialOverview";
import NetWorthCard from "./NetWorthCard";
import CashFlowCards from "./CashFlowCards";
import AttentionList from "./AttentionList";
import UpcomingList from "./UpcomingList";
import { UPCOMING_DAYS } from "../../../constants/financialOverview";

interface Props {
	loading: boolean;
	data: FinancialOverview | null;
	error: string;
	onRetry: () => void;
	onOpenPeriod: (period: ReportPeriod) => void;
}

/** Overview tab - everything as of today (no date filter). */
export default function OverviewTab({ loading, data, error, onRetry, onOpenPeriod }: Props) {
	if (loading && !data) {
		return <div className='rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500'>Loading overview...</div>;
	}

	if (error && !data) {
		return (
			<div className='rounded-2xl border border-rose-200 bg-rose-50 p-10 text-center text-sm text-rose-700'>
				{error}{" "}
				<button
					type='button'
					onClick={onRetry}
					className='font-semibold underline'
				>
					Try again
				</button>
			</div>
		);
	}

	if (!data) return null;

	return (
		<div className='space-y-6'>
			<NetWorthCard
				netWorth={data.net_worth}
				asOf={data.as_of}
			/>

			<CashFlowCards
				items={data.cash_flow}
				onOpen={onOpenPeriod}
			/>

			<div className='grid gap-6 xl:grid-cols-2'>
				<AttentionList
					items={data.attention}
					asOf={data.as_of}
				/>
				<UpcomingList
					items={data.upcoming}
					asOf={data.as_of}
					days={UPCOMING_DAYS}
				/>
			</div>
		</div>
	);
}

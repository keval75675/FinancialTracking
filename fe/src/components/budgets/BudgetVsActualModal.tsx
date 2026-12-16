import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Info } from "lucide-react";
import { ResponsiveDialog } from "../ui/ResponsiveDialog";
import BudgetReportView from "./BudgetReportView";
import { Budget } from "../../models/budget";
import { budgetService } from "../../services/budgetService";
import { DASHBOARD_BUDGET_STORAGE_KEY } from "../../constants/budget";
import { clampToBudget, getPeriodTypeLabel } from "../../utils/budget";
import { formatDisplayDate } from "../../utils/fixedDeposit";

interface Props {
	open: boolean;
	/** Date whose budget period is shown first - the latest date of the dashboard period (see latestDateInRange) */
	asOf: string | null;
	/** The dashboard is filtered by an account - budgets always cover every account */
	accountFiltered?: boolean;
	onClose: () => void;
}

/** Budget vs actual of the active budgets, opened from the Dashboard. */
export default function BudgetVsActualModal({ open, asOf, accountFiltered = false, onClose }: Props) {
	const [budgets, setBudgets] = useState<Budget[]>([]);
	// the budget picked last time is shown again (also after a reload)
	const [selectedId, setSelectedId] = useState(() => localStorage.getItem(DASHBOARD_BUDGET_STORAGE_KEY) || "");
	const [loading, setLoading] = useState(false);
	const [error, setError] = useState("");

	// reloaded on every open - budgets may have changed on the Budgets page
	useEffect(() => {
		if (!open) return;

		let cancelled = false;
		const load = async () => {
			try {
				setLoading(true);
				setError("");
				const data = await budgetService.getAll({ status: "ACTIVE" });
				if (cancelled) return;
				setBudgets(data);
				// keep the budget picked last time while it still exists
				setSelectedId((prev) => (data.some((x) => x.id === prev) ? prev : data[0]?.id || ""));
			} catch (err) {
				console.error(err);
				if (!cancelled) setError("Failed to load your budgets.");
			} finally {
				if (!cancelled) setLoading(false);
			}
		};
		load();

		return () => {
			cancelled = true;
		};
	}, [open]);

	const selectBudget = (id: string) => {
		setSelectedId(id);
		localStorage.setItem(DASHBOARD_BUDGET_STORAGE_KEY, id);
	};

	if (!open) return null;

	const budget = budgets.find((x) => x.id === selectedId) || null;
	const startAt = budget && asOf ? clampToBudget(asOf, budget) : null;

	let periodNote = "";
	if (budget && asOf && startAt !== asOf) {
		periodNote =
			asOf < budget.start_date
				? `This budget starts on ${formatDisplayDate(budget.start_date)}, after the dashboard period - showing its first period.`
				: `This budget ended on ${formatDisplayDate(budget.end_date)}, before the dashboard period - showing its last period.`;
	}

	return (
		<ResponsiveDialog
			open={open}
			title='Budget vs Actual'
			size='6xl'
			onOpenChange={(next) => {
				if (!next) onClose();
			}}
			bodyClassName=''
		>
			<div data-testid='dashboard-budget'>
				{loading && budgets.length === 0 ? (
					<p className='px-4 md:px-6 py-10 text-center text-sm text-muted'>Loading budgets...</p>
				) : error ? (
					<p className='px-4 md:px-6 py-10 text-center text-sm text-danger'>{error}</p>
				) : !budget ? (
					<div className='m-6 rounded-2xl border border-dashed border-border bg-surface-2 p-10 text-center text-sm text-muted'>
						No active budgets yet.{" "}
						<Link
							to='/budgets'
							className='font-semibold text-primary hover:underline'
						>
							Create a budget
						</Link>{" "}
						to compare your planned and actual spending.
					</div>
				) : (
					<>
						<div className='flex flex-col gap-3 border-b bg-surface-2 px-4 md:px-6 py-4 md:flex-row md:items-end md:justify-between'>
							<div className='w-full md:max-w-sm'>
								<label
									htmlFor='dashboard-budget-select'
									className='text-xs font-medium uppercase tracking-wide text-muted'
								>
									Budget
								</label>
								<select
									id='dashboard-budget-select'
									value={selectedId}
									onChange={(e) => selectBudget(e.target.value)}
									className='mt-2 w-full rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-fg outline-none focus:border-primary focus:ring-2 focus:ring-primary/20'
								>
									{budgets.map((item) => (
										<option
											key={item.id}
											value={item.id}
										>
											{item.name} ({getPeriodTypeLabel(item.period_type)})
										</option>
									))}
								</select>
							</div>
							<Link
								to='/budgets'
								className='text-sm font-medium text-primary hover:underline'
							>
								Manage budgets
							</Link>
						</div>

						<div
							className='space-y-1 px-4 md:px-6 pt-4 text-xs text-muted'
							data-testid='dashboard-budget-notes'
						>
							{periodNote && <Note text={periodNote} />}
							{accountFiltered && (
								<Note text='Budgets cover all your accounts - the account filter of the dashboard does not apply here.' />
							)}
							<Note text='Spent is net of refunds, the dashboard charts show spending without refunds - the amounts can differ slightly.' />
						</div>

						{/* a new budget starts with a fresh view (period, navigation) */}
						<BudgetReportView
							key={budget.id}
							budget={budget}
							initialAsOf={startAt}
						/>
					</>
				)}
			</div>
		</ResponsiveDialog>
	);
}

function Note({ text }: { text: string }) {
	return (
		<p className='flex items-start gap-2'>
			<Info
				size={14}
				className='mt-0.5 shrink-0 text-primary'
			/>
			<span>{text}</span>
		</p>
	);
}

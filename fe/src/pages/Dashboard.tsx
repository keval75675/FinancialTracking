/* eslint-disable react-hooks/exhaustive-deps */
import { useEffect, useState } from "react";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid, Legend } from "recharts";
import API from "../services/api";
import CategoryMonthlyChart from "../components/dashboard/CategoryMonthlyChart";
import SubCategoryDrilldown from "../components/dashboard/SubCategoryDrilldown";
import CashFlowChart from "../components/dashboard/CashFlowChart";
import { formatCurrency, formatCompactCurrency } from "../utils/format";
import DashboardFilter from "../components/dashboard/DashboardFilter";
import { getDateRange, getPreviousDateRange } from "../utils/helper";
import { ChartColumn } from "lucide-react";
import BudgetVsActualModal from "../components/dashboard/BudgetVsActualModal";
import { latestDateInRange } from "../utils/budget";

type DashboardSummary = {
	income: number;
	expense: number;
	saving: number;
};

export default function Dashboard() {
	const [data, setData] = useState([]);
	const [categoryMonthlyData, setCategoryMonthlyData] = useState([]);
	const [subCategoryData, setSubCategoryData] = useState([]);
	const [subCategoryMonthlyData, setSubCategoryMonthlyData] = useState([]);
	const [selectedCategory, setSelectedCategory] = useState("");
	const [selectedCategoryId, setSelectedCategoryId] = useState<number | null>(null);
	const [cashFlowData, setCashFlowData] = useState([]);
	const [summary, setSummary] = useState({
		income: 0,
		expense: 0,
		saving: 0,
	});
	const [previousSummary, setPreviousSummary] = useState<DashboardSummary>({ income: 0, expense: 0, saving: 0 });
	const [previousRange, setPreviousRange] = useState<{ fromDate: string; toDate: string } | null>(null);
	const [accounts, setAccounts] = useState([]);
	const [accountBalance, setAccountBalance] = useState<number | null>(null);
	const [showAccountTooltip, setShowAccountTooltip] = useState(false);
	const range = getDateRange("currentFY");
	const [filters, setFilters] = useState({
		period: "currentFY",
		fromDate: range.fromDate,
		toDate: range.toDate,
		accountId: "",
		includeInReports: false,
	});
	// filters of the data on screen (filters above may be edited but not applied yet)
	const [appliedFilters, setAppliedFilters] = useState(filters);
	const [showBudget, setShowBudget] = useState(false);

	useEffect(() => {
		loadAccounts();
		loadData();
	}, []);

	const updateAccountBalance = (account: any) => {
		if (filters.accountId) {
			const acc = account.find((a: any) => String(a.id) === String(filters.accountId));
			setAccountBalance(acc ? Number(acc.current_balance) : 0);
		} else {
			const total = account.reduce((s: number, a: any) => s + (Number(a.current_balance) || 0), 0);
			setAccountBalance(total);
		}
	};

	useEffect(() => {
		updateAccountBalance(accounts);
	}, [accounts]);

	const loadAccounts = async () => {
		const res = await API.get("/master/accounts/balances");
		setAccounts(res.data);
	};

	// LOAD REPORT
	const prepareParameter = () => {
		const params = new URLSearchParams();

		if (filters.fromDate) {
			params.append("from_date", filters.fromDate);
		}

		if (filters.toDate) {
			params.append("to_date", filters.toDate);
		}

		if (filters.accountId) {
			params.append("account_id", filters.accountId);
		}

		params.append("include_in_reports", String(filters.includeInReports));
		return params;
	};
	const summarize = (rows: any[]): DashboardSummary =>
		rows.reduce(
			(totals, item) => ({
				income: totals.income + Number(item.income || 0),
				expense: totals.expense + Number(item.expense || 0),
				saving: totals.saving + Number(item.saving || 0),
			}),
			{ income: 0, expense: 0, saving: 0 },
		);
	const getComparisonText = (current: number, previous: number) => {
		const difference = current - previous;
		const percentage = previous === 0 ? (current === 0 ? "0.0%" : "new") : `${((difference / Math.abs(previous)) * 100).toFixed(1)}%`;
		return `${formatCurrency(difference)} (${percentage}) vs previous`;
	};
	const loadSubcategoryReports = async (categoryId: number) => {
		const params = prepareParameter();
		params.set("category_id", String(categoryId));

		const [totalRes, monthlyRes] = await Promise.all([
			API.get(`/dashboard/subcategory-report?${params.toString()}`),
			API.get(`/dashboard/subcategory-monthly-report?${params.toString()}`),
		]);
		setSubCategoryData(totalRes.data);
		setSubCategoryMonthlyData(monthlyRes.data);
	};
	const loadData = async () => {
		try {
			setAppliedFilters(filters);
			const params = prepareParameter();
			const nextPreviousRange = getPreviousDateRange(filters.period, filters.fromDate, filters.toDate);
			const previousParams = new URLSearchParams(params);
			if (nextPreviousRange) {
				previousParams.set("from_date", nextPreviousRange.fromDate);
				previousParams.set("to_date", nextPreviousRange.toDate);
			}
			const [res, previousRes] = await Promise.all([
				API.get(`/dashboard/monthly-report?${params.toString()}`),
				nextPreviousRange ? API.get(`/dashboard/monthly-report?${previousParams.toString()}`) : Promise.resolve({ data: [] }),
			]);

			setData(res.data);
			setSummary(summarize(res.data));
			setPreviousSummary(summarize(previousRes.data));
			setPreviousRange(nextPreviousRange);
			updateAccountBalance(accounts);

			const categoryRes = await API.get(`/dashboard/category-monthly-report?${params.toString()}`);
			setCategoryMonthlyData(categoryRes.data);

			const cashRes = await API.get(`/dashboard/cash-flow?${params.toString()}`);

			setCashFlowData(cashRes.data);

			if (selectedCategoryId !== null) {
				await loadSubcategoryReports(selectedCategoryId);
			}
		} catch (err) {
			console.error(err);
		}
	};

	const handleReset = () => {
		const range = getDateRange("currentMonth");
		setFilters({
			period: "currentMonth",
			fromDate: range.fromDate,
			toDate: range.toDate,
			accountId: "",
			includeInReports: false,
		});
	};

	const handleCategoryClick = async (item: any) => {
		try {
			setSelectedCategory(item.category);
			const categoryId = Number(item.category_id);
			setSelectedCategoryId(categoryId);
			await loadSubcategoryReports(categoryId);
		} catch (err) {
			console.error(err);
		}
	};

	return (
		<>
			<div className='min-w-0'>
				{/* HEADER */}
				<div className='flex items-center justify-between mb-6'>
					<div>
						<h1 className='text-3xl font-bold text-gray-800'>Dashboard</h1>

						<p className='text-gray-500 mt-1'>Financial overview & reports</p>
					</div>

					<button
						type='button'
						onClick={() => setShowBudget(true)}
						title='Compare your budgets with the actual spending'
						className='flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 px-4 py-2.5 text-sm font-medium text-blue-700 transition hover:bg-blue-100'
					>
						<ChartColumn size={18} />
						Budget vs Actual
					</button>
				</div>
				<DashboardFilter
					filters={filters}
					setFilters={setFilters}
					accounts={accounts}
					onApply={loadData}
					onReset={handleReset}
				/>
				{/* SUMMARY CARDS */}
				<div className='grid grid-cols-1 md:grid-cols-4 gap-6 mb-6'>
					{previousRange && (
						<p className='md:col-span-4 -mb-4 text-sm text-gray-500'>
							Compared with {previousRange.fromDate} to {previousRange.toDate}
						</p>
					)}
					{/* INCOME */}
					<div className='bg-white rounded-2xl shadow p-6'>
						<p className='text-gray-500'>Total Income</p>

						<h2 className='text-3xl font-bold text-green-600 mt-2'>₹ {summary.income.toLocaleString()}</h2>
						<p className='text-xs text-gray-500 mt-2'>{getComparisonText(summary.income, previousSummary.income)}</p>
					</div>

					{/* EXPENSE */}
					<div className='bg-white rounded-2xl shadow p-6'>
						<p className='text-gray-500'>Total Expense</p>

						<h2 className='text-3xl font-bold text-red-500 mt-2'>₹ {summary.expense.toLocaleString()}</h2>
						<p className='text-xs text-gray-500 mt-2'>{getComparisonText(summary.expense, previousSummary.expense)}</p>
					</div>

					{/* SAVING */}
					<div className='bg-white rounded-2xl shadow p-6'>
						<p className='text-gray-500'>Total Saving</p>

						<h2 className='text-3xl font-bold text-blue-600 mt-2'>₹ {summary.saving.toLocaleString()}</h2>
						<p className='text-xs text-gray-500 mt-2'>{getComparisonText(summary.saving, previousSummary.saving)}</p>
					</div>

					{/* ACCOUNT BALANCE */}
					<div
						className='bg-white rounded-2xl shadow p-6 relative'
						onMouseEnter={() => accounts.length > 1 && setShowAccountTooltip(true)}
						onMouseLeave={() => setShowAccountTooltip(false)}
					>
						<p className='text-gray-500'>Current Cash Flow</p>

						<h2 className='text-3xl font-bold text-gray-800 mt-2'>
							{accountBalance === null ? "₹ 0" : `₹ ${Number(accountBalance).toLocaleString()}`}
						</h2>

						{/* TOOLTIP - Show on hover if multiple accounts */}
						{showAccountTooltip && accounts.length > 1 && (
							<div className='absolute bottom-full mb-2 left-0 bg-gray-900 text-white text-sm rounded-lg p-3 w-64 shadow-lg z-50'>
								<p className='font-semibold mb-2'>Account Wise Balance</p>
								<div className='space-y-1 max-h-60 overflow-y-auto'>
									{accounts.map((acc: any) => (
										<div
											key={acc.id}
											className='flex justify-between text-xs'
										>
											<span>{acc.name}</span>
											<span className='font-semibold'>₹ {Number(acc.current_balance).toLocaleString()}</span>
										</div>
									))}
								</div>
								{/* Tooltip arrow */}
								<div className='absolute -bottom-1 left-4 w-2 h-2 bg-gray-900 transform rotate-45'></div>
							</div>
						)}
					</div>
				</div>

				{/* CHART */}
				<div className='bg-white rounded-2xl shadow p-6'>
					<div className='flex items-center justify-between mb-4'>
						<h2 className='text-xl font-semibold'>Monthly Financial Report</h2>
					</div>

					<div className='h-[450px]'>
						<ResponsiveContainer
							width='100%'
							height='100%'
						>
							<BarChart data={data}>
								<CartesianGrid strokeDasharray='3 3' />

								<XAxis dataKey='month' />

								<YAxis tickFormatter={(value) => formatCompactCurrency(value)} />

								<Tooltip formatter={(value: any) => formatCurrency(value)} />

								<Legend />

								{/* INCOME */}
								<Bar
									dataKey='income'
									fill='#10B981'
									radius={[8, 8, 0, 0]}
								/>

								{/* EXPENSE */}
								<Bar
									dataKey='expense'
									fill='#EF4444'
									radius={[8, 8, 0, 0]}
								/>

								{/* SAVING */}
								<Bar
									dataKey='saving'
									fill='#3B82F6'
									radius={[8, 8, 0, 0]}
								/>
							</BarChart>
						</ResponsiveContainer>
					</div>
				</div>
				<div className='mt-6'>
					<CategoryMonthlyChart
						data={categoryMonthlyData}
						onCategoryClick={handleCategoryClick}
					/>
					<SubCategoryDrilldown
						data={subCategoryData}
						monthlyData={subCategoryMonthlyData}
						selectedCategory={selectedCategory}
					/>
				</div>
				<div className='mt-6'>
					<CashFlowChart data={cashFlowData} />
				</div>
			</div>

			<BudgetVsActualModal
				open={showBudget}
				asOf={latestDateInRange(appliedFilters.toDate)}
				accountFiltered={!!appliedFilters.accountId}
				onClose={() => setShowBudget(false)}
			/>
		</>
	);
}

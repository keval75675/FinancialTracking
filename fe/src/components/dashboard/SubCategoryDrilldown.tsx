import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid, Legend } from "recharts";
import { formatCompactCurrency, formatCurrency } from "../../utils/format";

interface Props {
	data: any[];
	monthlyData: any[];
	selectedCategory: string;
}
const COLORS = ["#3B82F6", "#10B981", "#F59E0B", "#EF4444", "#8B5CF6", "#EC4899", "#14B8A6", "#F97316", "#6366F1", "#84CC16"];
export default function SubCategoryDrilldown({ data, monthlyData, selectedCategory }: Props) {
	if (!selectedCategory) return null;
	const total = data.reduce((sum, item) => sum + item.amount, 0);
	const monthlySeries = Array.from(
		new Map(monthlyData.map((item) => [item.subcategory_id, { id: item.subcategory_id, name: item.subcategory }])).values(),
	);
	const monthlyChartDataByMonth = new Map<string, any>();
	monthlyData.forEach((item) => {
		const chartRow = monthlyChartDataByMonth.get(item.month) || {
			month: item.month_label,
			monthKey: item.month,
		};
		chartRow[`subcategory_${item.subcategory_id}`] = item.amount;
		monthlyChartDataByMonth.set(item.month, chartRow);
	});
	const monthlyChartData = Array.from(monthlyChartDataByMonth.values()).sort((a, b) => a.monthKey.localeCompare(b.monthKey));
	return (
		<div className='bg-white rounded-2xl shadow p-6 mt-6'>
			{/* HEADER */}
			<div className='mb-6'>
				<h2 className='text-2xl font-bold text-gray-800'>{selectedCategory} Breakdown</h2>

				<p className='text-gray-500 mt-1'>Detailed subcategory spending analysis</p>
			</div>

			{/* MONTHLY COMPARISON */}
			<div className='mb-8'>
				<h3 className='text-lg font-semibold mb-3'>Monthly Subcategory Comparison</h3>
				{monthlyChartData.length > 0 ? (
					<div className='h-[350px]'>
						<ResponsiveContainer
							width='100%'
							height='100%'
						>
							<BarChart data={monthlyChartData}>
								<CartesianGrid strokeDasharray='3 3' />
								<XAxis dataKey='month' />
								<YAxis tickFormatter={(value) => formatCompactCurrency(value)} />
								<Tooltip formatter={(value: any) => formatCurrency(value)} />
								<Legend />
								{monthlySeries.map((subcategory: any, index) => (
									<Bar
										key={subcategory.id}
										dataKey={`subcategory_${subcategory.id}`}
										name={subcategory.name}
										fill={COLORS[index % COLORS.length]}
									/>
								))}
							</BarChart>
						</ResponsiveContainer>
					</div>
				) : (
					<p className='text-gray-500'>No subcategory expenses found for the selected filters.</p>
				)}
			</div>

			{/* TABLE */}
			<div className='mt-8 overflow-auto'>
				<table className='w-full'>
					<thead className='bg-gray-100'>
						<tr>
							<th className='p-3 text-left'>SubCategory</th>

							<th className='p-3 text-right'>Amount</th>
						</tr>
					</thead>

					<tbody>
						{data.map((item: any, i: number) => (
							<tr
								key={item.subcategory || i}
								className='border-t'
							>
								<td className='p-3'>{item.subcategory}</td>

								<td className='p-3 text-right font-semibold'>
									₹ {item.amount.toLocaleString()}
									<div className='text-xs text-gray-500'>{((item.amount / total) * 100).toFixed(1)}%</div>
								</td>
							</tr>
						))}
					</tbody>
				</table>
			</div>
		</div>
	);
}

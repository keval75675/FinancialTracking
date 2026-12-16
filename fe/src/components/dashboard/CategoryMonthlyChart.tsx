import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid, Legend } from "recharts";
import { formatCompactCurrency, formatCurrency } from "../../utils/format";

interface Props {
	data: any[];
	onCategoryClick: (category: { category_id: number; category: string }) => void;
}

const COLORS = ["#3B82F6", "#10B981", "#F59E0B", "#EF4444", "#8B5CF6", "#EC4899", "#14B8A6", "#F97316", "#6366F1", "#84CC16"];

export default function CategoryMonthlyChart({ data, onCategoryClick }: Props) {
	const categories = Array.from(new Map(data.map((item) => [item.category_id, { id: item.category_id, name: item.category }])).values());
	const dataByMonth = new Map<string, any>();
	data.forEach((item) => {
		const monthRow = dataByMonth.get(item.month_key) || {
			month: item.month,
			monthKey: item.month_key,
		};
		monthRow[`category_${item.category_id}`] = item.amount;
		dataByMonth.set(item.month_key, monthRow);
	});
	const monthlyData = Array.from(dataByMonth.values()).sort((a, b) => a.monthKey.localeCompare(b.monthKey));

	return (
		<div className='bg-white rounded-2xl shadow p-6'>
			<div className='flex items-center justify-between mb-4'>
				<h2 className='text-xl font-semibold'>Category-wise Monthly Spending</h2>
			</div>
			{monthlyData.length > 0 ? (
				<div className='h-[420px]'>
					<ResponsiveContainer
						width='100%'
						height='100%'
					>
						<BarChart
							data={monthlyData}
							margin={{ top: 8, right: 12, left: 4, bottom: 8 }}
						>
							<CartesianGrid strokeDasharray='3 3' />
							<XAxis dataKey='month' />
							<YAxis tickFormatter={(value) => formatCompactCurrency(value)} />
							<Tooltip formatter={(value: any) => formatCurrency(value)} />
							<Legend />
							{categories.map((category: any, index) => (
								<Bar
									key={category.id}
									dataKey={`category_${category.id}`}
									name={category.name}
									stackId='category-spend'
									fill={COLORS[index % COLORS.length]}
									onClick={() => onCategoryClick({ category_id: category.id, category: category.name })}
								/>
							))}
						</BarChart>
					</ResponsiveContainer>
				</div>
			) : (
				<p className='text-gray-500'>No category expenses found for the selected filters.</p>
			)}
		</div>
	);
}

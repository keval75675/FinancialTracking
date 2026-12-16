import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, Legend } from "recharts";
import { formatCompactCurrency, formatCurrency } from "../../utils/format";

interface Props {
	data: any[];
}

export default function CashFlowChart({ data }: Props) {
	return (
		<div className='bg-white rounded-2xl shadow p-6 mt-6'>
			{/* HEADER */}
			<div className='mb-6'>
				<h2 className='text-2xl font-bold text-gray-800'>Cash Flow Report</h2>

				<p className='text-gray-500 mt-1'>Inflow, outflow & running balance</p>
			</div>

			{/* CHART */}
			<div className='h-[400px]'>
				<ResponsiveContainer
					width='100%'
					height='100%'
				>
					<AreaChart data={data}>
						<CartesianGrid strokeDasharray='3 3' />

						<XAxis dataKey='date' />

						<YAxis tickFormatter={(value) => formatCompactCurrency(value)} />

						<Tooltip formatter={(value: any) => formatCurrency(value)} />

						<Legend />

						{/* INFLOW */}
						<Area
							type='monotone'
							dataKey='inflow'
							stackId='1'
							stroke='#10B981'
							fill='#10B981'
							fillOpacity={0.2}
						/>

						{/* OUTFLOW */}
						<Area
							type='monotone'
							dataKey='outflow'
							stackId='2'
							stroke='#EF4444'
							fill='#EF4444'
							fillOpacity={0.2}
						/>

						{/* BALANCE */}
						<Area
							type='monotone'
							dataKey='balance'
							stroke='#3B82F6'
							fill='#3B82F6'
							fillOpacity={0.2}
						/>
					</AreaChart>
				</ResponsiveContainer>
			</div>

			{/* TABLE */}
			{/* <div className='mt-8 overflow-auto'>
				<table className='w-full'>
					<thead className='bg-gray-100'>
						<tr>
							<th className='p-3 text-left'>Date</th>

							<th className='p-3 text-left'>Description</th>

							<th className='p-3 text-right'>Inflow</th>

							<th className='p-3 text-right'>Outflow</th>

							<th className='p-3 text-right'>Balance</th>
						</tr>
					</thead>

					<tbody>
						{data.map((item: any, i: number) => (
							<tr
								key={i}
								className='border-t'
							>
								<td className='p-3'>{item.date}</td>

								<td className='p-3'>{item.description}</td>

								<td className='p-3 text-right text-green-600'>{item.inflow > 0 ? `₹ ${item.inflow.toLocaleString()}` : "-"}</td>

								<td className='p-3 text-right text-red-500'>{item.outflow > 0 ? `₹ ${item.outflow.toLocaleString()}` : "-"}</td>

								<td className='p-3 text-right font-semibold'>₹ {item.balance.toLocaleString()}</td>
							</tr>
						))}
					</tbody>
				</table>
			</div> */}
		</div>
	);
}

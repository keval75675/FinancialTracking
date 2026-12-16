import { useLocation } from "react-router-dom";

export default function Navbar() {
	const location = useLocation();
	const user = JSON.parse(localStorage.getItem("user") || "{}");
	const getPageTitle = () => {
		switch (location.pathname) {
			case "/":
				return "Dashboard";

			case "/overview":
				return "Financial Overview";

			case "/transactions":
				return "Transactions";

			case "/recurring-transactions":
				return "Recurring Transactions";

			case "/budgets":
				return "Budget Planning";

			case "/liabilities":
				return "Liabilities";

			case "/import":
				return "Import Transactions";

			case "/settings/types":
				return "Types";

			case "/settings/categories":
				return "Categories";

			case "/settings/subcategories":
				return "Sub Categories";

			case "/settings/accounts":
				return "Accounts";

			case "/investment-accounts":
				return "Investment Accounts";

			case "/investments":
				return "Investment Master";

			case "/investment-holdings":
				return "Investment Holdings";

			case "/fixed-deposits":
				return "Fixed Deposits";

			case "/provident-funds":
				return "Provident Funds";

			default:
				return "Finance Tracker";
		}
	};

	return (
		<header className=' bg-white border-b px-6 py-4 flex justify-between items-center'>
			<div>
				<h1 className=' text-xl font-semibold text-gray-800'>{getPageTitle()}</h1>
				<p className=' text-sm text-gray-500'>
					{new Date().toLocaleDateString("en-IN", {
						weekday: "long",
						year: "numeric",
						month: "long",
						day: "numeric",
					})}
				</p>
			</div>

			{/* Right */}

			<div className=' flex items-center gap-4'>
				<div className='text-right'>
					<div className=' text-sm text-gray-500'>Welcome</div>
					<div className=' font-medium text-gray-800'>
						{user.first_name} {user.last_name}
					</div>
				</div>

				<div className=' w-10 h-10 rounded-full bg-blue-600 text-white flex items-center justify-center font-semibold'>
					{user?.first_name?.charAt(0)}
					{user?.last_name?.charAt(0)}
				</div>
			</div>
		</header>
	);
}

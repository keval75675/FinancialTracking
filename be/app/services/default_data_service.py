from app.models.models import (
    Category,
    SubCategory,
    Account
)

def create_default_data(
    db,
    user_id
):
    needs = Category(
        name="Needs",
        type_id= 2,
        user_id=user_id,
        include_in_reports=True
    )

    wants = Category(
        name="Wants",
        type_id= 2,
        user_id=user_id,
        include_in_reports=True
    )

    active_income = Category(
        name="Income",
        type_id=1,
        user_id=user_id,
        include_in_reports=True
    )

    investment = Category(
        name="Investment",
        type_id=2,
        user_id=user_id,
        include_in_reports=True
    )

    transfer = Category(
        name="Transfer",
        type_id=2,
        user_id=user_id,
        include_in_reports=True
    )

    db.add_all([
        needs,
        wants,
        active_income,
        investment,
        transfer
    ])

    db.flush()

    add_subcategory(db,needs,"Bills","electricity,water,bill")
    add_subcategory(db,needs,"Rent","rent")
    add_subcategory(db,needs,"Groceries","dmart,bigbasket,grocery")
    add_subcategory(db,needs,"Car/Fuel","petrol,diesel,hpcl,iocl,bpcl,cng")
    add_subcategory(db,needs,"Education","school,college,fees")
    add_subcategory(db,needs,"Recharge","jio,airtel,vi,recharge")
    add_subcategory(db,needs,"Hospital","hospital,medical,doctor")
    add_subcategory(db,needs,"EMI","emi,loan")
    add_subcategory(db,wants,"Restaurants","swiggy,zomato,restaurant")
    add_subcategory(db,wants,"Shopping","amazon,flipkart,myntra")
    add_subcategory(db,wants,"Shopping","amazon,flipkart,myntra")
    add_subcategory(db,wants,"Entertainment","netflix,hotstar")
    add_subcategory(db,wants,"Cloth","shirt,pant,cloth")
    add_subcategory(db,wants,"Miscellaneous","")
    add_subcategory(db,active_income,"Active Income","salary,payroll,bonus")
    add_subcategory(db,active_income,"Passive Income","Interest,dividend,rental income")
    add_subcategory(db,investment,"Mutual Fund","groww,mutual fund,sip,MF")
    add_subcategory(db,investment,"Stocks","zerodha,kite,stock")
    add_subcategory(db,investment,"Gold","gold")
    add_subcategory(db,investment,"PPF/PF","ppf,pf")
    add_subcategory(db,investment,"Insurance","insurance,premium")
    add_subcategory(db,investment,"RD","rd")
    add_subcategory(db,transfer,"Transfer In","transfer in")
    add_subcategory(db,transfer,"Transfer Out","transfer out")
    db.add(
        Account(
            name="Cash",
            user_id=user_id
        )
    )
    db.add(
        Account(
            name="Primary Bank",
            user_id=user_id
        )
    )
    db.commit()

def add_subcategory(
    db,
    category,
    name,
    keywords=""
):
    db.add(
        SubCategory(
            name=name,
            category_id=category.id,
            keywords=keywords,
            user_id=category.user_id
        )
    )
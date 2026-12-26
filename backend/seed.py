"""Optional demo seeder. Never runs in production unless --demo is explicitly passed."""
import datetime as dt
import sys
from db import Session, Menu
import services as sv

DAYS = [
    ("Poha, Boiled egg, Tea", "Rajma, Rice, Roti", "Samosa, Tea", "Paneer butter masala, Roti, Rice"),
    ("Idli, Sambar, Coffee", "Chole, Rice, Roti", "Bhel puri", "Aloo gobi, Dal, Roti"),
    ("Aloo paratha, Curd", "Kadhi, Rice, Roti", "Vada pav", "Egg curry, Matar paneer, Rice"),
]


def main():
    if "--demo" not in sys.argv:
        print("Refusing to seed fake demo data without --demo flag. Use Admin -> Upload PDF or Edit Menu for real menus.")
        return
    start = sv.today() - dt.timedelta(sv.today().weekday())
    with Session() as s:
        if not s.query(Menu).first():
            for i in range(14):
                for meal, items in zip(sv.MEALS, DAYS[i % 3]):
                    s.add(Menu(date=start + dt.timedelta(i), meal_type=meal, menu_items=items.split(", ")))
            s.commit()
    print("Demo sample menu seeded.")


if __name__ == "__main__":
    main()

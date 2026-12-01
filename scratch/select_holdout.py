import random

target_15 = {1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159}
all_ids = [i for i in range(1, 162) if i not in target_15]

random.seed(7)
holdout_40 = sorted(random.sample(all_ids, 40))

print(f"Total available non-target IDs: {len(all_ids)}")
print(f"Holdout 40 IDs (seed 7): {holdout_40}")
print(f"Count: {len(holdout_40)}")

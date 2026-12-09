import random


def roll_two_dice_set():
    """Returns a set of two random integers between 1 and 6."""
    return {random.randint(1, 6), random.randint(1, 6)}


def simulate(num_trials=1000):
    same_value_count = 0
    sum_seven_count = 0

    for _ in range(num_trials):
        dice_set = roll_two_dice_set()

        # Case 1: Both dice have the same value
        if len(dice_set) == 1:
            same_value_count += 1

        # Case 2: The sum of dice values is 7
        # Note: If both dice are the same, sum = 2x; won't equal 7.
        if len(dice_set) == 2 and sum(dice_set) == 7:
            sum_seven_count += 1

    print(f"Total trials: {num_trials}")
    print(f"Same value count: {same_value_count}")
    print(f"Sum = 7 count: {sum_seven_count}")
    print(f"Probability of same values: {same_value_count / num_trials:.2f}")
    print(f"Probability of sum = 7: {sum_seven_count / num_trials:.2f}")


# Run the simulation
simulate(1000)


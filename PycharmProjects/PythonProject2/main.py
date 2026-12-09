def minor(matrix, i, j):
    """
    Returns the (n-1)x(n-1) minor matrix after removing row i and column j.
    """
    return [row[:j] + row[j+1:] for row in (matrix[:i] + matrix[i+1:])]


def determinant(matrix):
    """
    Recursively computes the determinant of an n x n matrix.
    """
    n = len(matrix)

    # Base cases
    if n == 1:
        return matrix[0][0]
    if n == 2:
        # ad - bc
        return matrix[0][0]*matrix[1][1] - matrix[0][1]*matrix[1][0]

    # Recursive expansion by first row
    det = 0
    for col in range(n):
        cofactor = ((-1) ** col) * matrix[0][col] * determinant(minor(matrix, 0, col)) #(-1) ** col uses bitshifting to determine sign based on col (positive index = even, negative index = odd)
        det += cofactor

    return det


#main

n = int(input("Enter the size n of the n x n matrix: "))

print("Enter the matrix row by row (space-separated):")
A = []
for _ in range(n):
    row = list(map(float, input().split()))
    A.append(row)

print()

print("\nThe determinant of the matrix is:", determinant(A))

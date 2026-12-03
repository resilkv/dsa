import sys

def power_of_four(numbers):
    if not numbers:
        return 0

    if numbers[0] >0:
        return power_of_four(numbers[1:])
    return numbers[0] ** 4 + power_of_four(numbers[1:])

def main():
    input_lines = sys.stdin.read().splitlines()
    if not input_lines:
        return

    def process_values(index,remaining):

        if remaining == 0:
           return []

        x = int(input_lines[index])
        numbers = list(map(int,input_lines[index+1].split()))
        result = power_of_four(numbers) if len(numbers) == x else -1
        return [result] + process_values(index+2,remaining-1)

    result = process_values(1,int(input_lines[0]))
    print(*result,sep="\n")

if __name__ =="__main__":
    main()

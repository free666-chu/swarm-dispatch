"""简单数学工具：斐波那契数(迭代实现)与奇偶判断。"""


def fib(n):
    """返回第 n 个斐波那契数，fib(0)=0, fib(1)=1。"""
    if not isinstance(n, int):
        raise TypeError("n must be an int")
    if n < 0:
        raise ValueError("n must be non-negative")
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


def is_even(n):
    """判断整数 n 是否为偶数。"""
    if not isinstance(n, int):
        raise TypeError("n must be an int")
    return n % 2 == 0

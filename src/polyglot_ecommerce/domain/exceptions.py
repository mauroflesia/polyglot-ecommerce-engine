class EcommerceDomainError(Exception):
    pass


class OutOfStockError(EcommerceDomainError):
    pass


class RateLimitExceededError(EcommerceDomainError):
    pass


class ProductNotFoundError(EcommerceDomainError):
    pass


class CustomerNotFoundError(EcommerceDomainError):
    pass


class InvalidOrderError(EcommerceDomainError):
    pass

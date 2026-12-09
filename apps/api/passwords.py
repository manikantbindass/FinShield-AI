from argon2 import PasswordHasher

hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)

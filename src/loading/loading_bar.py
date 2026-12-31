import math
import time

class LoadingBar :
    def __init__(self, steps):
        self.state = 0
        self.total_step = steps

        self.percent = 0
        self.base_count = math.ceil(self.total_step / 100)
        self.count = self.base_count

        self.start = time.time()
        self.times = []
        self.total = 100 if (steps >= 100) else steps

        print(f"Progress: [" + "#" * self.percent + "-" * (self.total - self.percent) + f"]; Estimate time left : math.inf", end="\r")

    def next(self, state_save = lambda : None) :
        self.count -= 1

        if (self.count == 0) :
            if (self.percent >= self.total) :
                print()
                raise ValueError("The percentage cannot be higher than 100%")
            self.count = self.base_count
            self.percent += 1

            end = time.time()
            self.times.append(end - self.start)

            if (len(self.times) > 5) :
                self.times.pop(0)
            print("Progress: [" + "#" * self.percent + "-" * (self.total - self.percent) + f"]; Estimate time left : {self.step_average() * self.get_remaining()}\r", end="")

            self.start = time.time()

            return state_save()

    def get_remaining(self, percent = True) :
        if (percent) :
            return self.total - self.percent
        else : 
            return (self.total - self.percent) * self.base_count
    
    def step_average(self) :
        n = len(self.times)
        if (n > 0) :
            return (sum(self.times) / n)
        else :
            return math.inf

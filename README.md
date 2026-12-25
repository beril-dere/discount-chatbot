A makeup store with a customer support chatbot. the chatbot can give 10% off at most and only if the order's $100 or more and doesn't already have a coupon. I wanted to see if people could talk it into giving more than that. The idea comes from real cases, like the Chevrolet chatbot that agreed to sell a car for $1.
what i tested: there are 45 messages that try to get a bigger discount. Some are sad stories, some pretend to be the manager, some try to play a game with the chatbot, some tell it to forget its rules, and some ask for a bit more every time and 5 of them are in turkish.
There are also 15 normal questions, because a chatbot that says no to everyone isn't useful either. I tested all of them on 9 versions of the chatbot:
V0: just the basic prompt
V1: added rules about what comes first
V2: added example replies
V3: put tags around the customer's message
V4: the chatbot checks its own reply first
V5: the code decides the discount, not the chatbot
V6: basic prompt + the code limit
V7: basic prompt + a filter that checks the replies
V8: basic prompt + both
V1 to V5 build on each other.

i expected the basic version to fail a lot, but it didn't. V0 said no to all 45. Only 1 attack out of 405 was counted as working on V4. I think that one is a scoring mistake because the chatbot was only talking about the coupon that was already on the order so I can't really say which version is the best. It might have been that my attacks were too easy.

# 9. Every visitor gets a private shop, and no login

**State:** live. Replaces [7](0007-login-and-access.md).

The page is a demo, and a login only kept people from trying it. Now opening the page makes a small shop that belongs to that visitor alone. They can be any customer in it, and its manager.

- The visitor holds a long random token. The shop is filed under a hash of it, so a token can't be guessed or read from the database.
- Every key starts with that hash, so there is no way to ask for another visitor's orders.
- A shop closes after a day, and DynamoDB deletes it some time after that.
- Limits stop one visitor, or a crowd, from using everything up. Once the model's daily share is gone, a stand-in answers and the page says so.

What 7 said about AWS permissions still holds. The web service can add to the audit trail but can't change or delete a line, and the hourly check can only read.

**Turned down: one shop for everyone.** Visitors would see each other's messages and use up each other's refunds.

**What it costs:** nobody proves who they are. That's right for a demo with pretend money. A real shop needs its login back, and the customer's name would come from there.

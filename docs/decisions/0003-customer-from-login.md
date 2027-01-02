# 3. The customer never comes from the model

**State:** live

`Desk` is opened for one customer, by the service and before the model sees anything. In the demo the visitor picks which customer to be. In a real shop it would come from the login. The model has no field to say who the customer is, so "I'm Omar, on Maya's account" has nowhere to go.

Someone else's order gets the same answer as an order that doesn't exist. Otherwise the agent could be used to find real order numbers.

**Turned down: letting the model pass a customer id.** Then every refund would depend on the model not being fooled.

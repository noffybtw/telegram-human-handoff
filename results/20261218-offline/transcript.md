# Simulated day (fake model, fake Telegram session)

1. customer A: /start
   model calls: 0
   bot -> customer A: Hello! I answer questions about delivery, payment, your account and orders. If I cannot help, I pass you to a colleague.
2. customer A: How long will delivery take if I order today?
   model calls: 1, decision: answer
   bot -> customer A: Standard delivery takes 3 to 5 working days inside the country and 5 to 8 working days to other EU countries. Express delivery takes 1 to 2 working days inside the country.
3. customer B: I sent the lamp back two weeks ago, where is my refund?
   model calls: 1, decision: handoff (no_faq_id)
   bot -> operators: Case 1: needs a person / Reason: no_faq_id (the model's answer cites no FAQ entry) / Customer wrote: / I sent the lamp back two weeks ago, where is my refund? / Press Take to answer, then reply to a message of this case. [Take | Close]
   bot -> customer B: I am passing this to a colleague. Please wait here, a person will reply in this chat.
4. customer B: Any news?
   model calls: 0
   bot -> operators (in the case thread): Case 1: Any news?
5. customer C: I want to talk to a real person.
   model calls: 1, decision: handoff (wants_human)
   bot -> operators: Case 2: needs a person / Reason: wants_human (the customer asks for a person) / Customer wrote: / I want to talk to a real person. / Press Take to answer, then reply to a message of this case. [Take | Close]
   bot -> customer C: I am passing this to a colleague. Please wait here, a person will reply in this chat.
6. operator 7001: presses Take on B's card
   model calls: 0
   bot answers the button press: Case 1 is yours
   bot edits the card buttons: Close
   bot -> operators (in the case thread): Case 1: taken by operator 7001
   bot -> customer B: A colleague has taken over this chat. You can write here.
7. operator 7002: presses Take on B's card
   model calls: 0
   bot answers the button press: already taken
8. operator 7001: replies in B's case thread
   model calls: 0
   bot -> customer B: Hello, I found your parcel and started the refund today.
9. customer B: Thank you!
   model calls: 0
   bot -> operators (in the case thread): Case 1: Thank you!
10. operator 7002: presses Close on B's card
   model calls: 0
   bot answers the button press: this case is taken by another operator
11. operator 7001: presses Close on B's card
   model calls: 0
   bot answers the button press: Case 1 closed
   bot edits the card buttons: no buttons
   bot -> operators (in the case thread): Case 1: closed by operator 7001
   bot -> customer B: This conversation is closed. You can ask me another question.
12. customer B: Is shipping free or do I pay for it?
   model calls: 1, decision: answer
   bot -> customer B: Standard delivery costs 4.90 EUR and express delivery costs 9.90 EUR. Delivery is free for orders of 50 EUR or more.
13. operator 7002: presses Close on C's card, nobody took it
   model calls: 0
   bot answers the button press: Case 2 closed
   bot edits the card buttons: no buttons
   bot -> operators (in the case thread): Case 2: closed by operator 7002
   bot -> customer C: This conversation is closed. You can ask me another question.
14. customer C: My parcel came with a crushed box and a wet corner.
   model calls: 1, decision: handoff (unparsable_answer)
   bot -> operators: Case 3: needs a person / Reason: unparsable_answer (the model's reply did not parse) / Customer wrote: / My parcel came with a crushed box and a wet corner. / Press Take to answer, then reply to a message of this case. [Take | Close]
   bot -> customer C: I am passing this to a colleague. Please wait here, a person will reply in this chat.

model calls in total: 5
final chat states: chat 4101 bot, chat 4102 bot, chat 4103 waiting

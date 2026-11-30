class SecurityQuestionHandler:
    def __init__(self, answer_index, verify_answer):
        self.answer_index = answer_index
        self.verify_answer = verify_answer
        self.next_handler = None
    # Sets the next handler in the chain and returns it for chaining.
    def set_next(self, handler):
        self.next_handler = handler
        return handler
# Handles the security question verification and password update process.
    def handle(self, context):
        security = context["security"]
        answers = context["answers"]
        # Validates the security answer for the current question index.
        if not isinstance(answers, list) or len(answers) != 3:
            raise ValueError("Answer all three security questions.")
        expected = security[self.answer_index]["answer"]
        supplied = answers[self.answer_index]
        #Returns an error if an answer is incorrect
        if not isinstance(supplied, str) or not self.verify_answer(supplied.casefold(), expected):
            raise ValueError("A security answer is incorrect.")
        #If no errors, proceds to next handler
        if self.next_handler:
            return self.next_handler.handle(context)
        new_password = context["new_password"]
        if not isinstance(new_password, str) or len(new_password) < 8:
            raise ValueError("Enter a new password of at least 8 characters.")
        context["db"].execute("UPDATE users SET password=? WHERE id=?",
                              (context["hash_password"](new_password), context["user_id"]))
        return True

#creates a chain of security question handlers for password recovery, linking them in sequence.
def build_password_recovery_chain(verify_answer):
    chain = SecurityQuestionHandler(0, verify_answer)
    second = SecurityQuestionHandler(1, verify_answer)
    final = SecurityQuestionHandler(2, verify_answer)
    chain.set_next(second).set_next(final)
    return chain

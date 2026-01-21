export type CardInfo = {
  name: string;
  email: string;
  phone: string;
  address: string;
  city: string;
  state: string;
  zip: string;
  cardNumber: string;
  cardExpiration: string;
  cardCvv: string;
  type: string;
};

export const availableCardInfo: CardInfo[] = [
  {
    name: "João Silva",
    email: "joao.silva@example.com",
    phone: "11999990000",
    address: "Rua Principal, 123",
    city: "Cidade Exemplo",
    state: "SP",
    zip: "12345",
    cardNumber: "1234-5678-9012-3456",
    cardExpiration: "12/24",
    cardCvv: "123",
    type: "Visa",
  },
  {
    name: "Maria Souza",
    email: "maria.souza@example.com",
    phone: "21988880000",
    address: "Avenida Central, 456",
    city: "Cidade Exemplo",
    state: "RJ",
    zip: "12345",
    cardNumber: "1234-5678-9012-3456",
    cardExpiration: "12/24",
    cardCvv: "123",
    type: "Mastercard",
  },
  {
    name: "Pedro Santos",
    email: "pedro.santos@example.com",
    phone: "31977770000",
    address: "Rua das Flores, 789",
    city: "Cidade Exemplo",
    state: "MG",
    zip: "12345",
    cardNumber: "1234-5678-9012-3456",
    cardExpiration: "12/24",
    cardCvv: "123",
    type: "Visa",
  },
];

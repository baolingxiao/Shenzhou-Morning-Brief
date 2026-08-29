import { createContext, useContext, type ReactNode } from 'react'

type UserSessionValue = {
  sessionId: string
}

const UserSessionContext = createContext<UserSessionValue>({ sessionId: 'local-user' })

export function UserSessionProvider({ children }: { children: ReactNode }) {
  return (
    <UserSessionContext.Provider value={{ sessionId: 'local-user' }}>
      {children}
    </UserSessionContext.Provider>
  )
}

export function useUserSession(): UserSessionValue {
  return useContext(UserSessionContext)
}

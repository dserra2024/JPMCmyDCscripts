import netmiko
import ssl
import sys
import multiprocessing
from jsonrpclib import Server, ProtocolError

#ping 110.10.47.2 -c 10 -Q 0xB8
#[admin@att210 ~]$ tcpdump -nni vlan801 -v host 110.10.47.2 -c 10

tcpdump_output = "THIS IS THE TCPDUMP OUTPUT"

#DEFINING SWITCH FOR NETMIKO	
att210 = {
    "device_type": "arista_eos",
    "host": "att210",
    "username": "admin",
    "password": "\n",
}

mrv467 = {
    "device_type": "arista_eos",
    "host": "mrv467",
    "username": "admin",
    "password": "\n",
}



def disable_timestamp_prompt(switch):
    '''The timestamp in the prompt is messing up Netmiko as Netmiko is expecting the prompt to look exactly the same from start
    to finish of the command.  This function disables the timestamp prompt for the switch hostname'''
    with netmiko.ConnectHandler(**switch) as net_connect:
        net_connect.send_config_set(["no prompt %H.%D{%H:%M:%S}%P"])
        print("\n\nTimestamp prompt on switch",switch["host"],"has been removed\n\n")


def enable_timestamp_prompt(switch):
    '''This function puts the timestamp back on the command prompt. '''
    with netmiko.ConnectHandler(**switch) as net_connect:
        net_connect.send_config_set(["prompt %H.%D{%H:%M:%S}%P"])
        print("\n\nTimestamp prompt on switch",switch["host"],"has been added back\n\n")



def tcpdump(ok261_Po_47_ip,nextHopInt):
    '''This function will be used to run tcpdump on a switch.  It has been defined as a separate function so it can be run in parallel by the multiprocessing library.'''
    #print("TCPDUMP STARTING", ok261_Po_47_ip, nextHopInt.lower())
    with netmiko.ConnectHandler(**att210) as att210_SSH_for_TCPDUMP:
        tcpdumpCMD = 'bash tcpdump -nni ' + nextHopInt.lower() + ' -v host ' + ok261_Po_47_ip + ' -c 10'
        print('TCPDUMP STARTING WITH COMMAND \"', tcpdumpCMD,'\"\n')
        tcpdump_output = att210_SSH_for_TCPDUMP.send_command(tcpdumpCMD, expect_string=r"#", read_timeout=120)
        #tcpdump_output = att210_SSH_for_TCPDUMP.send_command("bash tcpdump -nni vlan801 -v host 110.10.47.3 -c 10", expect_string=r"#", read_timeout=120)
        print("HERE IS THE INTERNAL FUNCTION tcpdump_output ==",tcpdump_output)


if __name__ == "__main__":
    #Disable SSL Certification Validation
    try:
        _create_unverified_https_context = ssl._create_unverified_context
    except AttributeError:
        # Legacy Python that doesn't verify HTTPS certificates by defaulti
        pass
    else:
        # Handle target environment that doesn't support HTTPS verification
        ssl._create_default_https_context = _create_unverified_https_context

    #Get IP address from ok261 po1.47 as we will use this IP address as the destination for ping'''
    ok261Req = Server("https://admin:\n@ok261/command-api")
    response = ok261Req.runCmds(1, ['show ip interface brief'])
    ok261_Po_47_ip = response[0]["interfaces"]["Port-Channel1.47"]["interfaceAddress"]["ipAddr"]["address"]
    print("We retrieved ok261 Po1.47 IP as", ok261_Po_47_ip)

    #Get next hop interface on att210 for ok261_Po_47_ip so we can use it for tcpdump
    att210Req = Server("https://admin:\n@att210/command-api")
    response = att210Req.runCmds(1, ['show ip route ' + ok261_Po_47_ip])
    foundRoute = list(response[0]['vrfs']['default']['routes'].keys())[0]
    nextHopInt = response[0]['vrfs']['default']['routes'][foundRoute]['vias'][0]['interface']
    print('ATT210 is using route',foundRoute,'to get to',ok261_Po_47_ip,'with next hop interface', nextHopInt)
    #Make sure there is only one next hop to reach ok261_Po_47_ip.  Otherwise we can't do tcpdump on multiple hops.
    if len(response[0]['vrfs']['default']['routes'][foundRoute]['vias']) != 1:
        sys.exit()
    
    try:
        disable_timestamp_prompt(mrv467)
        disable_timestamp_prompt(att210)
        # Establish SSH connection
        with netmiko.ConnectHandler(**mrv467) as mrv467_SSH:
            #print("Successfully connected to mrv467")

            # Send a command and print the output
            print("Host---Po543(MRV467)e53/1----Et1/1(LD534)\n\n")
            output = mrv467_SSH.send_command("sh lldp neighbors e53/1")
            print(output+"\n\n")

            print("EOS Version\n\n")
            output = mrv467_SSH.send_command("sh ver | sec software")
            print(output+"\n\n")

            print("QOS Trust Settings\n\n")
            output = mrv467_SSH.send_command("sh qos interfaces po543 trust")
            print(output+"\n\n")

        p1 = multiprocessing.Process(target=tcpdump, args=(ok261_Po_47_ip,nextHopInt,))
        p1.start()


        with netmiko.ConnectHandler(**att210) as att210_SSH:
            pingCMD = 'bash ping ' + ok261_Po_47_ip + ' -c 10 -Q 0xB8'
            print('Pinging',ok261_Po_47_ip,'with command \"', pingCMD, '\"\n')
            output = att210_SSH.send_command(pingCMD ,expect_string=r"#", read_timeout=40)
            print(output+"\n\n")

        print("HERE IS THE POST tcpdump_output!!!==",tcpdump_output)

        #THINGS TO GO BACK AND FIX.
        #1.) GO BACK AND DYNAMICALLY DETERMINE THE IP ADDRESS FOR MRV472 PO2.47 INTERFACE
        #2.) DYNAMICALLY OBTAIN THE INTERFACE TCPDUMP WILL USE ON ATT210.  DO THIS BY USING THE API TO GRAB THE NEXT HOP
        #      FOR SHOW IP ROUTE {IP ON MRV472 PO2.47 WHICH IS 110.10.47.2 TODAY).

        #!!!COME BACK TO THIS ONE.  I DON'T SEE A SWITCH THAT WE CAN USE TO PING THROUGH THE FABRIC.  UNFORTUNATLEY
        # SWITCH LD534 IS CONNECTED TO EVERY SINGLE SWITCH IN THE FABRIC SO I CAN'T USE THIS TO SOURCE PINGS FROM.
        # WHEN I SOLVE THIS, DO THE FOLLOWING:
        # LOG INTO MRV467 AND GRAB THE LOOP0 IP, THEN FROM ld534 PING THAT LOOP IP USING ping {mrv467-Lo0} -c 10 -Q 0xB8

    except Exception as e:
        print("An error occurred: ",e)
        print("Re-enabling timestamp")
        try:
           enable_timestamp_prompt(att210)
        except Exception as e:
           print('Re-enabling timstamp FAILED!!  Enter "prompt %H.%D{%H:%M:%S}%P" manually on the switches"')

    enable_timestamp_prompt(mrv467)
    enable_timestamp_prompt(att210)

